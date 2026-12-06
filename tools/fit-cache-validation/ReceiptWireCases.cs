using System.Collections.Immutable;
using System.Numerics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;

internal static class ReceiptWireCases {
    static string Hash(string v)=>Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(v)));
    static string Key(int i)=>Hash("receipt-wire-fit-"+i);
    static readonly FitOutput Fit=new(true,ImmutableArray.Create(Vector3.One),ImmutableArray.Create(Vector3.UnitZ));
    static readonly (string Defs,string Target,int Index,bool Supported,int Tag)[] Cases=[
        ("LongBodyApparel\nOuterShell","LongBodyApparel",0,true,3),
        ("InnerTop\nInnerTop\nTopcoat","InnerTop",1,false,2),
        ("CloakLong\nFastener","Fastener",-1,true,5),
        ("First\nOuterLayer","OuterLayer",0,true,5),
        ("ExtremeReference","ExtremeReference",int.MinValue,false,4),
        ("A","A",int.MaxValue,true,1), // Equal cost, preserve the old bytes.
        ("Unrelated","Équipment/別",int.MinValue,false,0),
        ("Inner\nOuter","Inner\nOuter",2,true,1)
    ];
    static FitReceipt Row(int i){
        var c=Cases[i];
        var slot=new FitSlot(new OutfitKey("Shape"+i,c.Defs),c.Target,"pose-夜"+i,c.Index);
        return new(slot,Hash("signature-"+i)){SupportedFormat=c.Supported};
    }
    static OutfitKey Seen(int i)=>new("HistoryShape","Layer"+i);
    static void Check(bool ok,string why){if(!ok)throw new Exception(why);}
    static byte[] Legacy(FitReceipt row){
        using var stream=new MemoryStream();using var w=new BinaryWriter(stream);
        w.Write(row.SupportedFormat);w.Write(Convert.FromHexString(row.Signature));
        w.Write(row.Slot.Outfit.Shape);w.Write(row.Slot.Outfit.OrderedDefs);
        w.Write(row.Slot.Target);w.Write(row.Slot.Context);w.Write(row.Slot.Index);
        return stream.ToArray();
    }

    static void VerifyWire(){
        var flags=BindingFlags.Static|BindingFlags.NonPublic;
        var encode=typeof(FitStore).GetMethod("Metadata",flags)!;
        var plain=typeof(FitStore).GetMethod("LegacyMetadata",flags)!;
        var decode=typeof(FitStore).GetMethod("Receipt",flags)!;
        FitReceipt? Read(string id,byte[] bytes)=>(FitReceipt?)decode.Invoke(null,[id,bytes]);
        for(int i=0;i<Cases.Length;i++){
            var row=Row(i);var c=Cases[i];string id=row.Slot.Id;
            var wire=(byte[])encode.Invoke(null,[row])!;
            var old=(byte[])plain.Invoke(null,[row])!;
            Check(old.SequenceEqual(Legacy(row)),"Legacy wire changed");
            Check(wire[0]==c.Tag,"Wrong tag "+i);
            Check(c.Tag<=1?wire.SequenceEqual(old):wire.Length<old.Length,"Failed strictly-smaller rule");
            foreach(var packet in new[]{old,wire}){
                var got=Read(id,packet);
                Check(got?.Slot==row.Slot && got.Signature==row.Signature && got.SupportedFormat==c.Supported,"Wrong logical metadata");
                Check(Read(id,packet[..^1])==null && Read(id,[..packet,(byte)0])==null,"Accepted truncated/trailing metadata");
                Check(Read(Hash("wrong-slot"),packet)==null,"Accepted wrong slot address");
            }
            if(c.Tag>1){
                var bad=wire.ToArray();bad[^1]=127;Check(Read(id,bad)==null,"Invalid target reference accepted");
                bad=wire.ToArray();bad[0]=6;Check(Read(id,bad)==null,"Unknown representation accepted");
            }
            if(c.Tag==3){
                var overlong=wire[..^1].Concat(new byte[]{128,0}).ToArray();
                Check(Read(id,overlong)==null,"Noncanonical integer accepted");
            }
        }
    }

    public static void Main(string[] args){
        string mode=args[0],install=args[1],save=args[2];
#if BASELINE
        var store=new FitStore(save);
#else
        var store=new FitStore(install,save);
#endif
#if !BASELINE && !PREVIOUS
        if(mode is "prefix-geometry-write" or "prefix-geometry-read"){
            var db=new SharedFigureRuntime.Contracts.FitCacheDatabaseV2(store.DirectoryPath);
            byte[] basis=Enumerable.Range(0,256).Select(i=>(byte)i).ToArray();
            byte[] history=SharedFigureRuntime.Contracts.FitPayloadCodecV2.Pack([1,4,9],null).Data;
            for(int i=0;i<2;i++){
                string slot=Hash("prefix geometry slot "+i),key=Hash("prefix geometry key "+i);
                byte[] raw=[(byte)i,..basis];
                if(mode=="prefix-geometry-write")
                    Check(db.WriteGeometryWithHistory(slot,key,7,db.Epoch,raw,basis,[44],history,default,null,
                        out _,compactHistory:true),"Geometry catalogue write failed");
                byte[] packet=db.ReadCurrent(slot,key,7,out _,out var source)??throw new InvalidDataException();
                Check(SharedFigureRuntime.Contracts.FitPayloadCodecV2.Unpack(packet,source).AsSpan().SequenceEqual(raw),
                    "Geometry catalogue read differed");
            }
            Console.WriteLine("{}");return;
        }
        if(mode=="cancel-during-publication"){
            var db=new SharedFigureRuntime.Contracts.FitCacheDatabaseV2(store.DirectoryPath);
            using var stop=new CancellationTokenSource();
            try{
                db.WriteWithHistory(Hash("cancelled slot"),Hash("cancelled input"),1,db.Epoch,[41],[42],
                    null,[43],stop.Token,mergeRecent:old=>{stop.Cancel();return old;});
                throw new InvalidOperationException("Cancelled publication committed");
            }catch(OperationCanceledException) when(stop.IsCancellationRequested){}
            Console.WriteLine("{}");return;
        }
#endif
        if(mode=="wires"){VerifyWire();Console.WriteLine("{}");return;}
        bool single=mode.StartsWith("legacy")||mode=="schema1";
        int n=single?1:Cases.Length;
        if(mode=="seed"||mode=="repeat"||mode=="legacy-seed"||mode=="schema1"){
            for(int i=0;i<n;i++){
                if(mode=="legacy-seed"){store.Remember(Seen(73));store.Remember(Seen(74));}
                else store.Remember(Seen(mode=="repeat"?100+i:i));
                Check(store.Write(Key(i),Fit,1,store.Epoch,default,Row(i)),"Fit write failed");
            }
        }
#if !BASELINE && !PREVIOUS
        if(mode=="legacy-bulk")store.StartMigration().GetAwaiter().GetResult();
#endif
        if(mode=="legacy-one")Check(store.Read(Key(0),1,store.Epoch,Row(0).Slot)!=null,"Existing geometry missing");
        // A targeted, public read would already hit the incumbent and defer its V1 history restoration
        // to the receipt catalogue. Exercise private targeted import on its actual old file as well.
        if(mode=="legacy-one"){
            var import=typeof(FitStore).GetMethod("ImportOne",BindingFlags.Instance|BindingFlags.NonPublic)!;
            import.Invoke(store,["ref-"+Row(0).Slot.Id]);
        }
        if(mode is "legacy-one" or "legacy-bulk"){
            // ReadReceipts itself finishes all outstanding imports. Check retirement before
            // invoking it, so it cannot repair an ineffective targeted/background operation.
            string old=Path.Combine(save,"ClothingFitCache59","ref-"+Row(0).Slot.Id+".fit");
            Check(!File.Exists(old),"V1 source still present before scanning receipts");
        }
        if(mode is "seed" or "repeat" or "legacy-seed" or "schema1"){Console.WriteLine("{}");return;}
        var receipts=store.ReadReceipts();
        var visible=new List<int>();var recent=new List<string[]>();
        for(int i=0;i<n;i++){
            var row=Row(i);
            var hit=store.Read(Key(i),1,store.Epoch,row.Slot);
            Check(hit!=null && hit.Positions[0]==Vector3.One && hit.Normals[0]==Vector3.UnitZ,"Missing exact geometry");
            var found=receipts.SingleOrDefault(r=>r.Slot.Id==row.Slot.Id);
            if(found==null)continue;
            Check(found.Slot==row.Slot && found.Signature==row.Signature && found.SupportedFormat==row.SupportedFormat,"Receipt differs on reopen");
            visible.Add(i);recent.Add(found.Recent.Select(k=>k.OrderedDefs).ToArray());
        }
        Console.WriteLine(JsonSerializer.Serialize(new{verifiedGeometry=n,visible,recent}));
    }
}
