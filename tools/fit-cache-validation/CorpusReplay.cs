using System.Collections.Immutable;
using System.Numerics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;
#if !BASELINE
using SharedFigureRuntime.Contracts;
#endif

// Feed the same exported bits and actual fit receipts into the selected production store.
internal static class CorpusReplay {
    static (ImmutableArray<Vector3>,ImmutableArray<Vector3>) Vectors(byte[] bytes){
        using var r=new BinaryReader(new MemoryStream(bytes));
        ImmutableArray<Vector3> Read(){
            var a=ImmutableArray.CreateBuilder<Vector3>(bytes.Length/24);
            for(int i=0;i<a.Capacity;i++)a.Add(new(r.ReadSingle(),r.ReadSingle(),r.ReadSingle()));
            return a.MoveToImmutable();
        }
        return(Read(),Read());
    }
    static void Main(string[] argv){
        string root=argv[0],mode=argv[1],sample=argv[2],save=Environment.GetEnvironmentVariable("FIT_REPLAY_SAVE_ROOT")??Path.Combine(root,"saves");
#if BASELINE
        var store=new FitStore(save);
#else
        var store=new FitStore(Path.Combine(root,"install"),save);
        var packets=mode=="read-packets"?new FitCacheDatabaseV2(store.DirectoryPath):null;
        if(mode=="migrate"){
            if(!store.StartMigration().Wait(TimeSpan.FromMinutes(2))||!store.MigrationComplete||
               Directory.Exists(Path.Combine(save,"ClothingFitCache59")))
                throw new InvalidDataException("Background migration did not retire its owned sources");
        }
#endif
        var rows=JsonDocument.Parse(File.ReadAllText(Path.Combine(sample,"manifest.json"))).RootElement.GetProperty("rows");
        bool explicitHistory=mode=="seed-snapshot";
        bool seed=mode=="seed"||explicitHistory;
        int accepted=0;
        var expected=new Dictionary<string,(FitReceipt Receipt,OutfitKey[] History)>();
        foreach(var row in rows.EnumerateArray()){
            if(argv.Length==4&&row.GetProperty("group").GetString()!=argv[3])continue;
            string S(string name)=>row.GetProperty(name).GetString()!;
            byte[] B(string field)=>File.ReadAllBytes(Path.Combine(sample,S(field)));
            var names=row.GetProperty("outfit").EnumerateArray().Select(x=>x.GetString()!).ToArray();
            string key=S("key");int index=row.GetProperty("index").GetInt32(),format=row.GetProperty("format").GetInt32();
            var outfit=OutfitKey.Of(S("shape"),names);var receipt=new FitReceipt(new(outfit,S("target"),S("context"),index),S("signature"));
            expected[receipt.Slot.Id]=(receipt,JsonSerializer.Deserialize<OutfitKey[]>(row.GetProperty("history"))!);
            if(receipt.Slot.Id!=S("slotId"))throw new InvalidDataException("slot metadata mismatched");
            if(seed){
                // A rejected earlier wardrobe can still be part of the original recent history.
                foreach(var seen in expected[receipt.Slot.Id].History.Reverse())store.Remember(seen);
            }
            var raw=B("body");var source=B("source");long epoch=store.Epoch;
#if !BASELINE
            if(packets!=null){
                var stored=packets.ReadCurrentOnWorker(receipt.Slot.Id,key,format,out var actualEpoch,out var basis,default);
                if(actualEpoch!=epoch||stored==null||!FitPayloadCodecV2.Unpack(stored,basis).AsSpan().SequenceEqual(raw)||
                   (basis!=null&&!FitPayloadCodecV2.Unpack(basis,null).AsSpan().SequenceEqual(source)))
                    throw new InvalidDataException("Stored output/basis differs from independent solver bytes");
                if(packets.Read(receipt.Slot.Id,key,format,checked(epoch+1))!=null||
                   packets.Read(receipt.Slot.Id,key,format==5?15:5,epoch)!=null)
                    throw new InvalidDataException("Wrong epoch or format hit");
            }
#endif
            if(mode is "wrong-key" or "bad-stamp"){
                bool miss=format==5?store.Read(key,raw.Length/24,epoch,receipt.Slot)==null:
                    store.ReadSheet(key,epoch,receipt.Slot)==null;
                if(!miss)throw new InvalidDataException("Unexpected fit hit on denied identity");
                accepted++;
                continue;
            }
            if(format==5){
                var(p,n)=Vectors(raw);
                if(seed){
                    var fit=new FitOutput(true,p,n);
#if BASELINE
                    if(!store.Write(key,fit,p.Length,epoch,CancellationToken.None,receipt))throw new IOException("V5 seed failed");
#else
                    var(sp,sn)=Vectors(source);
                    if(!store.Write(key,fit,p.Length,epoch,CancellationToken.None,receipt,new Geometry(sp,sn,[],"replay-source"),
                        history:explicitHistory?expected[receipt.Slot.Id].History:null))
                        throw new IOException("V5 seed failed");
#endif
                }
                if(store.Read(key,p.Length,epoch,receipt.Slot) is not { } verified||
                   !System.Runtime.InteropServices.MemoryMarshal.AsBytes(verified.Positions.AsSpan()).SequenceEqual(raw.AsSpan(0,p.Length*12))||
                   !System.Runtime.InteropServices.MemoryMarshal.AsBytes(verified.Normals.AsSpan()).SequenceEqual(raw.AsSpan(p.Length*12)))
                    throw new InvalidDataException("V5 output changed");
            }else{
                using var stream=new MemoryStream();
                using(var w=new BinaryWriter(stream,Encoding.UTF8,true)){w.Write(1);w.Write(key);w.Write(raw,1,raw.Length-1);}
                var wire=stream.ToArray();var sealedWire=SHA256.HashData(wire).Concat(wire).ToArray();
                if(seed){
#if BASELINE
                    bool ok=store.WriteSheet(key,epoch,b=>b.AsSpan().SequenceEqual(sealedWire),()=>wire,receipt);
#else
                    bool ok=store.WriteSheet(key,epoch,b=>b.AsSpan().SequenceEqual(sealedWire),()=>wire,receipt,()=>source,history:explicitHistory?expected[receipt.Slot.Id].History:null);
#endif
                    if(!ok)throw new IOException("V15 seed failed");
                }
                if(!sealedWire.AsSpan().SequenceEqual(store.ReadSheet(key,epoch,receipt.Slot)))throw new InvalidDataException("V15 output changed");
            }
            accepted++;
        }
        var receipts=store.ReadReceipts().Where(x=>expected.ContainsKey(x.Slot.Id)).ToArray();
        if(receipts.Length!=(mode=="bad-stamp"?0:accepted)||receipts.Any(r=>{
            var match=expected[r.Slot.Id];
            return r.Slot!=match.Receipt.Slot||r.Signature!=match.Receipt.Signature||
                r.SupportedFormat!=match.Receipt.SupportedFormat||!match.History.SequenceEqual(r.Recent);
        }))throw new InvalidDataException("Per-row receipt or history changed");
        Console.WriteLine(accepted);
    }
}
