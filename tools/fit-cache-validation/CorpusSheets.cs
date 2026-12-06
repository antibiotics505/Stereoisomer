using System.Security.Cryptography;
using RatkinFacePlaybackTest.ClothingCache;
using V=UnityEngine.Vector3;
namespace RatkinFacePlaybackTest;

static partial class AutomaticClothingFit59 {
    internal static void CorpusProfile(string name,string shape,Part source){
        profiles[name]=new(){mode="drape",defName=name,fixedAbove=.89f,freeBelow=.2f,clearance=.006f,
            maxMove=.12f,maxStretch=1.6f,coveredTailRoot=true};
        sources[(name,shape)]=source;profileKeys[(name,shape)]="synthetic-drape-v1";
    }
}

internal static class CorpusSheets {
    // One regular gridded skirt/torso surface. Pleats, waist, hips and angular asymmetry
    // vary by garment; support proportions vary by shape. Triangles are independent inputs.
    static Part Surface(int sides,int levels,float width,float depth,float offset,int cut,int shape,float rotation=0){
        V[] p=new V[sides*levels],n=new V[p.Length];
        for(int i=0;i<levels;i++)for(int j=0;j<sides;j++){
            float h=(float)i/(levels-1),a=j*(2*MathF.PI/sides);
            float waist=-.040f*MathF.Exp(-MathF.Pow((h-.61f)/.15f,2));
            float hips=.042f*MathF.Exp(-MathF.Pow((h-.37f)/.18f,2));
            float shoulders=.027f*MathF.Exp(-MathF.Pow((h-.84f)/.10f,2));
            float pleat=cut<0?0:.009f*MathF.Cos((5+cut)*a+.32f*h)*(1-h);
            float hem=cut<0?0:.045f*(cut%3)*MathF.Pow(1-h,2);
            float asym=.008f*MathF.Sin(a*3+.2f*h+shape*.15f);
            float d=.30f+waist+hips+shoulders+pleat+hem+asym+offset;
            float x=width*d*MathF.Sin(a),z=depth*d*MathF.Cos(a);
            p[i*sides+j]=new(x,h+rotation*z,z-rotation*h);
        }
        int[] faces=new int[(levels-1)*sides*6];int at=0;
        for(int i=0;i<levels-1;i++)for(int j=0;j<sides;j++){
            int a=sides*i+j,b=sides*i+(j+1)%sides,c=a+sides,d=b+sides;
            foreach(int v in new[]{a,b,c,b,d,c})faces[at++]=v;
        }
        for(int q=0;q<faces.Length;q+=3){
            int a=faces[q],b=faces[q+1],c=faces[q+2];
            var normal=V.Cross(p[b]-p[a],p[c]-p[a]);
            n[a]+=normal;n[b]+=normal;n[c]+=normal;
        }
        for(int i=0;i<n.Length;i++)n[i]=n[i].normalized;
        var part=new Part(p,n,.30f);
        part.mesh.triangles=faces;
        return part;
    }
    static byte[] Vectors(Part p){
        using var bytes=new MemoryStream();using var w=new BinaryWriter(bytes);
        ClothingFitCache59.Vectors(w,p.basis);ClothingFitCache59.Vectors(w,p.normals);return bytes.ToArray();
    }
    public static void Main(string[] argv){
        string root=argv[0];int factor=int.Parse(argv[1]);
        int samples=argv.Length>2?int.Parse(argv[2]):0;
        Verse.UnityData.Owner=Environment.CurrentManagedThreadId;
        PlaybackMod.Pack.RootDir=Path.Combine(root,"install");Verse.GenFilePaths.SaveDataFolderPath=Path.Combine(root,"saves");
        var store=ClothingFitCache59.Store;var export=new CorpusExport(root,"sheets");
        string[] shapes=["Thin","FatChest","HulkChest","Child","ProxyTallNarrow","ProxyShortBroad"];
        (float W,float D)[] forms=[(.90f,.91f),(1.12f,1.12f),(1.16f,.98f),(.81f,.84f),(.79f,1.03f),(1.20f,.85f)];
        string[] defs=["FixtureInnerShirt","RK_Cardigan","FixturePleatedSkirt","FixtureOuterCoat","FixtureCape","RK_WorkerWear","RK_KO_AcademicUniform"];
        (int S,int H,float W,float D,float Gap)[] styles=[(16,12,1,1,.006f),(32,19,1.04f,1.04f,.012f),
            (32,24,1f,1.03f,.013f),(48,27,1.06f,1.04f,.021f),(48,36,1.05f,1.08f,.028f),(32,22,1.01f,1.01f,.008f),(48,24,1.02f,1.02f,.014f)];
        int[][] outfits=[[0],[1],[2],[0,1],[0,3],[0,4],[0,1,3],[0,2,4],[1,4]];
        if(samples>0){
            shapes=Enumerable.Range(0,samples).Select(i=>"Contour"+i.ToString("D4")).ToArray();
            forms=Enumerable.Range(0,samples).Select(i=>(1.0f+.07f*i/samples,1.0f+.052f*i/samples)).ToArray();
        }
        var src=new Part[defs.Length];
        for(int g=0;g<src.Length;g++){
            var t=styles[g];src[g]=Surface(t.S,t.H*factor,t.W,t.D,t.Gap,g,0);
        }
        int rejected=0;var rejects=new List<string>();
        for(int m=0;m<shapes.Length;m++){
            string shape=shapes[m];var f=forms[m];
            var selections=samples>0?new int[][]{[m%3]}:m==0?outfits.Concat(new int[][]{[5],[6]}):outfits;
            foreach(var order in selections){
                string[] names=order.Select(i=>defs[i]).ToArray();
                var outfit=OutfitKey.Of(shape,names);store.Remember(outfit);
                var body=Surface(48,25,f.W,f.D,0,-1,m);
                var lower=new List<Part>();
                for(int i=0;i<order.Length;i++){
                    int g=order[i];var source=src[g];var target=names[i];
                    AutomaticClothingFit59.CorpusProfile(target,shape,source);
                    string signature=CorpusExport.Hash(string.Join("/",new[]{shape,target,ClothingFitCache59.Fingerprint(source),ClothingFitCache59.Fingerprint(body)}.Concat(lower.Select(ClothingFitCache59.Fingerprint))));
                    var receipt=new FitReceipt(new(outfit,target,"standing",i),signature);
                    var fit=AutomaticClothingFit59.Fit(target,shape,body,lower,source,true,outfit,"base",receipt:()=>receipt);
                    if(!fit.Pass){rejected++;rejects.Add(shape+"/"+string.Join("+",names)+"/"+target+": "+fit.Reason);break;}
                    var wire=store.ReadSheet(fit.CacheKey,store.Epoch,receipt.Slot)??throw new InvalidDataException("V15 missing");
                    if(wire.Length<101||wire[36]!=64||!wire.AsSpan(0,32).SequenceEqual(SHA256.HashData(wire.AsSpan(32))))throw new InvalidDataException("V15 prefix");
                    var payload=new byte[1+wire.Length-101];payload[0]=1;wire.AsSpan(101).CopyTo(payload.AsSpan(1));
                    export.Add("soft",15,shape,names,i,"standing","synthetic-drape-v1",receipt,store.ReceiptHistory(),
                        fit.CacheKey,Vectors(source),Vectors(fit.Part),payload);
                    lower.Add(fit.Part);
                }
            }
        }
        File.WriteAllLines(Path.Combine(root,"rejections.txt"),rejects);
        Console.WriteLine("skipped rejected fits: "+rejected);
    }
}
