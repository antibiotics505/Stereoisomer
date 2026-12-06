using System.Text.Json;
using System.Security.Cryptography;
using SharedFigureRuntime.Contracts;

internal static class GeometryLayout {
    static int Main(string[] args) {
        var root = Path.GetDirectoryName(Path.GetFullPath(args[0]))!;
        using var manifest = JsonDocument.Parse(File.ReadAllText(args[0]));
        using var metadata = JsonDocument.Parse(File.ReadAllText(args[2]));
        string mode = args[3];
        var store = new FitCacheDatabaseV2(args[1]);
        var indexed = manifest.RootElement.GetProperty("rows").EnumerateArray().Select((row,index)=>(row,index)).ToArray();
        if (mode.StartsWith("upgrade")) indexed = indexed.OrderBy(item => item.index % 2).ToArray();
        var blockFiles = new Dictionary<string,object>();
        foreach (var (row,index) in indexed) {
            string Text(string prop) => row.GetProperty(prop).GetString()!;
            string slot = Text("slotId"), key = Text("key");
            int format = row.GetProperty("format").GetInt32();
            byte[] body = File.ReadAllBytes(Path.Combine(root,Text("body")));
            byte[] source = File.ReadAllBytes(Path.Combine(root,Text("source")));
            var header = metadata.RootElement.GetProperty(slot);
            byte[]? Blob(string prop) => header.GetProperty(prop).ValueKind == JsonValueKind.Null
                ? null : header.GetProperty(prop).GetBytesFromBase64();
            if (mode.StartsWith("chunk")) {
                int size = int.Parse(mode[5..]);
                string directory = args[1];
                Directory.CreateDirectory(directory);
                string Save(byte[] bytes) {
                    string hash = Convert.ToHexString(SHA256.HashData(bytes));
                    string path = Path.Combine(directory,hash);
                    if (!File.Exists(path)) File.WriteAllBytes(path,bytes);
                    return hash;
                }
                byte[] residual = (byte[])body.Clone();
                int prefix = body.Length - source.Length;
                for (int i = 0; i < source.Length; i++) residual[prefix+i] ^= source[i];
                var chunks = new List<string>();
                using var decoded = new MemoryStream();
                for (int offset = 0; offset < residual.Length; offset += size) {
                    var block = residual.AsSpan(offset,Math.Min(size,residual.Length-offset)).ToArray();
                    var fragmentPacket = FitPayloadCodecV2.PackGeometry(block,null).Data;
                    chunks.Add(Save(fragmentPacket));
                    decoded.Write(FitPayloadCodecV2.Unpack(fragmentPacket,null));
                }
                byte[] verified = decoded.ToArray();
                byte[] reference = FitPayloadCodecV2.PackGeometry(source,null).Data;
                var restored = FitPayloadCodecV2.Unpack(reference,null);
                for (int i = 0; i < restored.Length; i++) verified[prefix+i] ^= restored[i];
                if (!verified.AsSpan().SequenceEqual(body)) throw new InvalidDataException("Chunk roundtrip failed");
                blockFiles[slot] = new { chunks, basis=Save(reference), digest=Convert.ToHexString(SHA256.HashData(residual)), length=residual.Length };
                continue;
            }
            bool old = mode == "old" || ((mode.StartsWith("mixed") || mode.StartsWith("upgrade")) && index % 2 == 0);
            if (old || mode.EndsWith("WithoutLookup")) {
                var value = old ? FitPayloadCodecV2.Pack(body,source) : FitPayloadCodecV2.PackGeometry(body,source);
                var history = Blob("history");
                if (!old) history = FitPayloadCodecV2.HistoryVersions(history,true)?.Best.Bytes;
                store.WriteWithHistory(slot,key,format,0,value.Data,Blob("receipt"),null,history,default,basis:value.Basis);
            } else {
                store.WriteGeometryWithHistory(slot,key,format,0,body,source,Blob("receipt"),Blob("history"),default,null,out _,compactHistory:true);
            }
            var packet = store.Read(slot,key,format,0,out var basis);
            if (packet == null || !FitPayloadCodecV2.Unpack(packet,basis).AsSpan().SequenceEqual(body))
                throw new InvalidDataException("Geometry mismatch " + slot);
        }
        if (mode.StartsWith("chunk")) {
            File.WriteAllText(Path.Combine(args[1],"chunks.json"),JsonSerializer.Serialize(blockFiles));
            return 0;
        }
        if (metadata.RootElement.GetProperty("recent") is {ValueKind:JsonValueKind.String} recent)
            store.WriteRecent(recent.GetBytesFromBase64(),0,default);
        return 0;
    }
}
