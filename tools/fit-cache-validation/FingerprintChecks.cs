using System.Text.Json;

internal sealed class Mesh {
    public (float x,float y)[] uv=[],uv2=[];
    public int[][] faces=[];
    public int subMeshCount=>faces.Length;
    public void GetTriangles(List<int> list,int index){list.Clear();list.AddRange(faces[index]);}
}
internal sealed class Part {
    public string anchor="骨/anchor";
    public Vector3[] basis=[],normals=[];
    public Mesh mesh=new();
    public int[] materialIds=[];
}

internal static class FingerprintChecks {
    static Part Sample(int length,int seed){
        var random=new Random(seed);
        int[] corners=[0,int.MinValue,1,-1,0x7f800000,unchecked((int)0xff800000),
            0x7fc00001,0x7fc00002,0x7f800001,0x00800000,unchecked((int)0x80000001)];
        float Value(int i)=>BitConverter.Int32BitsToSingle(i<corners.Length?corners[i]:unchecked((int)random.NextInt64(1L<<32)));
        Vector3[] Stream(int bias)=>Enumerable.Range(0,length).Select(i=>new Vector3(Value(i+bias),Value(i+1+bias),Value(i+2+bias))).ToArray();
        return new Part{basis=Stream(0),normals=Stream(1),materialIds=[4,1],mesh=new Mesh{
            uv=[(0,0),(1,-1)],uv2=[(-1,1),(0,0)],faces=[[2,1,0],[1,4,0]]}};
    }

    static string Check(Part part){
        var expected=Prior.Fingerprint(part);
        if(Current.Fingerprint(part)!=expected||Current.Fingerprint(part)!=expected)
            throw new Exception("Mesh fingerprint changed");
        return expected;
    }

    public static int Main(){
        int count=0;
        foreach(int n in new[]{0,1,5,31,192,768,1200}){
            for(int seed=0;seed<12;seed++){Check(Sample(n,seed));count++;}
        }
        var changes=new Action<Part>[]{
            p=>p.anchor+="a",p=>p.basis[3].z=17f,p=>p.normals[3].x=19f,p=>p.mesh.uv[0].x=1f,
            p=>p.mesh.uv2[0].y=2f,p=>p.materialIds[0]=9,p=>Array.Reverse(p.mesh.faces[0]),
            p=>p.basis[0].x=BitConverter.Int32BitsToSingle(int.MinValue)
        };
        var different=new HashSet<string>{Check(Sample(13,3))};
        foreach(var change in changes){
            var p=Sample(13,3);change(p);
            if(!different.Add(Check(p)))throw new Exception("Changed mesh was not distinguished");
        }
        // A large vector span with tiny topology distinguishes a full-wire buffer
        // from the live-index list required by the host API. Time is diagnostic only.
        var large=Sample(131072,7);
        long before=GC.GetAllocatedBytesForCurrentThread();
        var old=Prior.Fingerprint(large);
        long originalBytes=GC.GetAllocatedBytesForCurrentThread()-before;
        before=GC.GetAllocatedBytesForCurrentThread();
        var current=Current.Fingerprint(large);
        long candidateBytes=GC.GetAllocatedBytesForCurrentThread()-before;
        if(old!=current)throw new Exception("Large mesh identity changed");
        Console.WriteLine(JsonSerializer.Serialize(new{exact=count,distinctChanges=changes.Length,packed=Current.UsedPacked,
            largeSpan=new{vertices=large.basis.Length,inputVectorBytes=24L*large.basis.Length,originalBytes,candidateBytes}}));
        return 0;
    }
}
