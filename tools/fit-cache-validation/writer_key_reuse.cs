// Standalone validation harness. Build separately against the two published solvers.
using System.Collections.Immutable;
using System.Security.Cryptography;
using System.Text.Json;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;

internal static class WriterKeyReuse {
    static string Hash(byte[] value)=>Convert.ToHexString(SHA256.HashData(value));
    static byte[] Bits(IEnumerable<(float X,float Y,float Z)> vectors){
        using var s=new MemoryStream();using var w=new BinaryWriter(s);
        foreach(var v in vectors){w.Write(v.X);w.Write(v.Y);w.Write(v.Z);}
        return s.ToArray();
    }
    static void Main(string[] args) {
        string root=args[0],save=args[1],scenario=args[2],output=args[3],oldKey=args[4];
        const string target="WitnessGarment",shape="WitnessBody";
        var original=OutfitKey.Of(shape,new[]{target});
        var chosen=scenario=="outer"?OutfitKey.Of(shape,new[]{target,"NonSolvingOuterTrim"}):original;
        string signature=Hash(System.Text.Encoding.UTF8.GetBytes(scenario=="signature"?"other-receipt":"same-receipt"));
        var slot=new FitSlot(chosen,target,scenario=="slot"?"other-context":"standing",0);
        var baseSlot=new FitSlot(original,target,"standing",0);
        var receipt=new FitReceipt(slot,signature);
        var wrong=Hash(System.Text.Encoding.UTF8.GetBytes("known absent key"));
        byte[] source,geometry;string key,origin;FitStore store;long commits;
        bool wrongMiss,oldAtOldSlot,oldAtNewSlot;
#if PANEL_WITNESS
        store=new FitStore(root,save);commits=store.Commits;
        var kernel=new PanelFitKernel59();
        RigidClothingFit59.Provider=new object();
        var (garment,labels)=RigidChecks.Plates(8);
        var body=RigidChecks.Box(-.55f,.55f,.11f,"fixed body");
        var rules=new[]{
            new RigidClothingFit59.PanelRule{id=7,angleMin=0,angleMax=0,angleStep=1,clearance=.009f},
            new RigidClothingFit59.PanelRule{id=19,angleMin=0,angleMax=0,angleStep=1,clearance=.009f,shortenToHem=true}};
        var joint=new RigidClothingFit59.JointRule{outer=7,inner=19,clearance=.014f,minOverlap=.02f,maxShift=.05f,halfWidth=.14f};
        var policy=new PanelFitKernel59.Policy(target,"fixture",false,.23f,labels,rules,joint);
        var input=new FitInput(kernel.CacheContract,"frozen fixture identity",JsonSerializer.Serialize(policy),
            chosen,garment,body,ImmutableArray<Geometry>.Empty){Receipt=receipt};
        key=input.Key; // Runs the published ComputeKey through its normal lazy entry.
        int n=garment.Positions.Length;
        bool Hit(string k,FitSlot address)=>!string.IsNullOrEmpty(k)&&store.Read(k,n,store.Epoch,address)!=null;
        oldAtOldSlot=Hit(oldKey,baseSlot);oldAtNewSlot=Hit(oldKey,slot);wrongMiss=!Hit(wrong,slot);
        var found=store.Read(key,n,store.Epoch,slot);
        origin=found==null?"solve":"disk";
        var fit=found??kernel.Solve(input,CancellationToken.None);
        if(!fit.Passed||found==null&&!store.Write(key,fit,n,store.Epoch,CancellationToken.None,receipt,garment))
            throw new InvalidDataException("Panel solve or persistence failed");
        source=Bits(garment.Positions.Concat(garment.Normals).Select(v=>(v.X,v.Y,v.Z)));
        geometry=Bits(fit.Positions.Concat(fit.Normals).Select(v=>(v.X,v.Y,v.Z)));
#else
        Verse.UnityData.Owner=Environment.CurrentManagedThreadId;
        PlaybackMod.Pack.RootDir=root;Verse.GenFilePaths.SaveDataFolderPath=save;
        store=ClothingFitCache59.Store;commits=store.Commits;
        var garment=CorpusSheets.Surface(16,12,1,1,.006f,0,0);
        var body=CorpusSheets.Surface(48,25,1,1,0,-1,0);
        AutomaticClothingFit59.CorpusProfile(target,shape,garment);
        bool Hit(string k,FitSlot address)=>!string.IsNullOrEmpty(k)&&store.ReadSheet(k,store.Epoch,address)!=null;
        oldAtOldSlot=Hit(oldKey,baseSlot);oldAtNewSlot=Hit(oldKey,slot);wrongMiss=!Hit(wrong,slot);
        var fit=AutomaticClothingFit59.Fit(target,shape,body,Array.Empty<Part>(),garment,true,chosen,"fixture",receipt:()=>receipt);
        if(!fit.Pass||fit.Part==null)throw new InvalidDataException("Sheet solve failed "+fit.Reason);
        key=fit.CacheKey;origin=fit.Origin;
        source=Bits(garment.basis.Concat(garment.normals).Select(v=>(v.x,v.y,v.z)));
        geometry=Bits(fit.Part.basis.Concat(fit.Part.normals).Select(v=>(v.x,v.y,v.z)));
        if(!Hit(key,slot))throw new InvalidDataException("Missing persisted sheet");
#endif
        File.WriteAllBytes(output,geometry);
        Console.WriteLine(JsonSerializer.Serialize(new{scenario,key,signature,slot=slot.Id,oldAtOldSlot,oldAtNewSlot,
            wrongMiss,origin,writes=store.Commits-commits,vertices=geometry.Length/24,
            sourceHash=Hash(source),geometryHash=Hash(geometry),sourceChanged=!geometry.AsSpan().SequenceEqual(source)}));
    }
}
