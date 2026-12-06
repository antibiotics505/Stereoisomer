using System.Collections.Immutable;
using System.Text.Json;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;
using N=System.Numerics.Vector3;

internal static class CorpusRigid {
    static byte[] Vectors(IEnumerable<N> positions,IEnumerable<N> normals){
        using var stream=new MemoryStream();using var w=new BinaryWriter(stream);
        foreach(var p in positions.Concat(normals)){w.Write(p.X);w.Write(p.Y);w.Write(p.Z);}
        return stream.ToArray();
    }
    internal static void Main(string[] argv){
        string root=argv[0];int factor=int.Parse(argv[1]);
        int samples=argv.Length>2?int.Parse(argv[2]):0;
        var export=new CorpusExport(root,"panels");
        var store=new FitStore(Path.Combine(root,"install"),Path.Combine(root,"saves"));
        var kernel=new PanelFitKernel59();
        RigidClothingFit59.Provider=new object();
        var rules=new[]{
            new RigidClothingFit59.PanelRule{id=7,angleMin=0,angleMax=0,angleStep=1,clearance=.009f},
            new RigidClothingFit59.PanelRule{id=19,angleMin=0,angleMax=0,angleStep=1,clearance=.009f,shortenToHem=true}};
        var joint=new RigidClothingFit59.JointRule{outer=7,inner=19,clearance=.014f,minOverlap=.02f,maxShift=.05f,halfWidth=.14f};
        string[] names=["RK_Plate","FixtureSegmentedVest","FixtureHipGuard"];
        string[] shapes=["Thin","FatChest","HulkChest","Child","ProxyTallNarrow","ProxyShortBroad"];
        var panels=new[]{8,12,20}.Select(grid=>RigidChecks.Plates(grid*factor)).ToArray();
        int[][] choices=[[0],[1],[2],[0,2],[1,0]];
        if(samples>0)shapes=Enumerable.Range(0,samples).Select(i=>"Contour"+i.ToString("D4")).ToArray();
        for(int s=0;s<shapes.Length;s++)foreach(int[] choicesForOutfit in samples>0?new int[][]{[s%3]}:choices){
            string shape=shapes[s];
            string[] outfitNames=choicesForOutfit.Select(x=>names[x]).ToArray();
            var outfit=OutfitKey.Of(shape,outfitNames);
            store.Remember(outfit);
            var body=RigidChecks.Box(-.55f,.55f,samples>0?.09f+.066f*s/samples:.09f+.009f*s,"body/"+shape);
            var lower=ImmutableArray.CreateBuilder<Geometry>();
            for(int i=0;i<choicesForOutfit.Length;i++){
                int variant=choicesForOutfit[i];string target=names[variant];var (geometry,labels)=panels[variant];
                var policy=new PanelFitKernel59.Policy(target,"fixture",false,.23f,labels,rules,joint);
                string signature=CorpusExport.Hash(string.Join("/",new[]{shape,target,body.Fingerprint,geometry.Fingerprint}.Concat(lower.Select(x=>x.Fingerprint))));
                var receipt=new FitReceipt(new(outfit,target,"standing",i),signature);
                var input=new FitInput(kernel.CacheContract,"fixture-mesh",JsonSerializer.Serialize(policy),outfit,geometry,body,lower.ToImmutable()){Receipt=receipt};
                var output=kernel.Solve(input,CancellationToken.None);
                if(!output.Passed){
                    File.AppendAllText(Path.Combine(root,"rejections.txt"),shape+"/"+string.Join("+",outfitNames)+"/"+target+": rigid solver rejection\n");break;
                }
                var result=Vectors(output.Positions,output.Normals);
                if(!store.Write(input.Key,output,geometry.Positions.Length,store.Epoch,CancellationToken.None,receipt,geometry))
                    throw new InvalidDataException("panel persistence");
                var read=store.Read(input.Key,geometry.Positions.Length,store.Epoch,receipt.Slot);
                if(read==null||!Vectors(read.Positions,read.Normals).AsSpan().SequenceEqual(result))throw new InvalidDataException("panel round-trip");
                export.Add("rigid",5,shape,outfitNames,i,"standing","synthetic-hinges-v1",receipt,store.ReceiptHistory(),
                    input.Key,Vectors(geometry.Positions,geometry.Normals),result,result);
                lower.Add(new(output.Positions,output.Normals,geometry.Indices,"solved/"+input.Key));
            }
        }
    }
}
