using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime.Contracts;

// New process, using the unmodified production read API against the offline scale database.
internal static class OutfitScaleChecks {
    static void Main(string[] args) {
        var directory=Path.Combine(args[0],"ClothingFitCache59");
        var db = new FitCacheDatabaseV2(directory);
        var store = new FitStore(args[0],Path.Combine(args[0],"independent-profile"));
        using var report = JsonDocument.Parse(File.ReadAllText(args[1]));
        bool compact=report.RootElement.TryGetProperty("metadata",out var metadata)&&
            metadata.TryGetProperty("compact_receipt",out var selected)&&selected.GetBoolean();
        const BindingFlags codecFlags=BindingFlags.NonPublic|BindingFlags.Static;
        var packetMethod=(!compact?typeof(FitStore).GetMethod("LegacyMetadata",codecFlags):null)
            ??typeof(FitStore).GetMethod("Metadata",codecFlags)!;
        var encodeReceipt=packetMethod.CreateDelegate<Func<FitReceipt,byte[]?>>();
        var parseReceipt = typeof(FitStore).GetMethod("Receipt", BindingFlags.NonPublic | BindingFlags.Static)!
            .CreateDelegate<Func<string,byte[],FitReceipt?>>();
        var parseHistory = typeof(FitStore).GetMethod("DecodeReceiptHistory", BindingFlags.NonPublic | BindingFlags.Static)!
            .CreateDelegate<Func<byte[],OutfitKey[]>>();
        int checkedRows = 0;
        foreach (var sample in report.RootElement.GetProperty("samples").EnumerateArray()) {
            string Field(string name) => sample.GetProperty(name).GetString()!;
            string id = Field("slot"), key = Field("key");
            int format = sample.GetProperty("fmt").GetInt32();
            var slot = new FitSlot(new(Field("shape"),Field("defs")),Field("target"),Field("context"),
                sample.GetProperty("index").GetInt32());
            if (slot.Id != id) throw new InvalidDataException("Slot id");
            var data = db.ReadCurrent(id,key,format,out var epoch,out var basis);
            var expected=File.ReadAllBytes(Path.Combine(args[2],Field("rawBody")));
            if (epoch != 0 || data == null || !FitPayloadCodecV2.Unpack(data,basis).AsSpan().SequenceEqual(expected))
                throw new InvalidDataException("Fit payload");
            if(format==5){
                var panel=store.Read(key,expected.Length/24,epoch,slot);
                if(panel==null || !MemoryMarshal.AsBytes(panel.Positions.AsSpan()).SequenceEqual(expected.AsSpan(0,expected.Length/2)) ||
                    !MemoryMarshal.AsBytes(panel.Normals.AsSpan()).SequenceEqual(expected.AsSpan(expected.Length/2)))
                    throw new InvalidDataException("Provider panel arrays");
            }else if(format==15){
                if(expected.Length==0||expected[0]!=1)throw new InvalidDataException("Expected canonical corpus sheet");
                var wire=store.ReadSheet(key,epoch,slot);
                if(wire==null||wire.Length!=100+expected.Length||
                   !wire.AsSpan(0,32).SequenceEqual(SHA256.HashData(wire.AsSpan(32)))||
                   System.Buffers.Binary.BinaryPrimitives.ReadInt32LittleEndian(wire.AsSpan(32))!=1||
                   wire[36]!=64||!wire.AsSpan(37,64).SequenceEqual(Encoding.ASCII.GetBytes(key))||
                   !wire.AsSpan(101).SequenceEqual(expected.AsSpan(1)))
                    throw new InvalidDataException("Provider sheet bytes");
            }else throw new InvalidDataException("Unrecognized fixture format");
            if (db.Read(id,key == new string('A',64) ? new string('B',64) : new string('A',64),format,epoch) != null)
                throw new InvalidDataException("Wrong key hit");
            var previous = Convert.FromHexString(id);
            for (int i=previous.Length-1;i>=0;i--) {
                if (previous[i]-- != 0) break;
            }
            var rows = db.ReceiptsWithHistory(epoch,Convert.ToHexString(previous),1);
            var expectedHistory = sample.GetProperty("history").Deserialize<OutfitKey[]>()!;
            if (rows.Count != 1 || rows[0].Id != id ||
                parseReceipt(id,rows[0].Receipt) is not { } receipt || receipt.Slot != slot ||
                receipt.Signature != Field("signature") || !receipt.SupportedFormat ||
                encodeReceipt(receipt) is not { } samePacket || !samePacket.AsSpan().SequenceEqual(rows[0].Receipt) ||
                rows[0].History is not { } history || !parseHistory(history).SequenceEqual(expectedHistory))
                throw new InvalidDataException("Receipt or historical Recent");
            checkedRows++;
        }
        if(store.Commits!=0||store.Failures!=0)throw new InvalidDataException("A sampled read wrote or failed");
        Console.WriteLine(JsonSerializer.Serialize(new {checkedRows,exactGeometry=true,exactProviderWire=true,
            exactReceipts=true,exactProductionReceiptEncoding=true,exactHistory=true,wrongKeyMiss=true,providerWrites=store.Commits}));
    }
}
