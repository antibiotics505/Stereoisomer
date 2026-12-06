using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;
using RatkinFacePlaybackTest;
using UnityEngine;

internal static class EnvelopeBits {
    static int pairs, arrays, floatCells, emptyArrays;
    static readonly IncrementalHash hash=IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
    static int[] Topology(int sides,int levels){
        var tri=new List<int>();
        for(int t=0;t<levels-1;t++)for(int a=0;a<sides;a++){
            int p=t*sides+a,q=t*sides+(a+1)%sides;
            tri.AddRange([p,q,p+sides,q,q+sides,p+sides]);
        }
        return tri.ToArray();
    }
    static Vector3[] Read(string path){
        using var file=File.OpenRead(path);using var r=new BinaryReader(file);
        var p=new Vector3[file.Length/24];
        for(int i=0;i<p.Length;i++)p[i]=new(r.ReadSingle(),r.ReadSingle(),r.ReadSingle());
        return p;
    }
    static object Make(Type t,Vector3[] points,int[] topology,bool? cover,bool rear,bool surface,bool[]? mask){
        var ctor=t.GetConstructors(BindingFlags.Instance|BindingFlags.NonPublic)
            .Single(c=>c.GetParameters().Length==7);
        return ctor.Invoke([points,topology,cover,rear,surface,(CancellationToken)default,mask]);
    }
    static object? Field(object item,string name)=>item.GetType().GetField(name,
        BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic)!.GetValue(item);
    static void Compare(Vector3[] points,int[] topology){
        bool[] mixed=Enumerable.Range(0,topology.Length/3).Select(i=>i%3!=0).ToArray();
        foreach(var (cover,rear,surface,mask) in new (bool?,bool,bool,bool[]?)[]{
            (false,false,false,null),(true,false,true,null),(null,false,true,mixed),(true,true,false,null)}){
            var e=Make(typeof(PreviousEnvelope),points,topology,cover,rear,surface,mask);
            var f=Make(typeof(GarmentEnvelope59),points,topology,cover,rear,surface,mask);
            foreach(string name in new[]{"radius","innerRadius","surfaceRadius"}){
                var old=(float[]?)Field(e,name);var cur=(float[]?)Field(f,name);
                if(old==null||cur==null){if(old!=cur)throw new Exception(name+" null mismatch");emptyArrays++;continue;}
                var a=MemoryMarshal.AsBytes(old.AsSpan());var b=MemoryMarshal.AsBytes(cur.AsSpan());
                if(!a.SequenceEqual(b))throw new Exception($"table {name} differs on pair {pairs}");
                hash.AppendData(b);floatCells+=cur.Length;arrays++;
            }
            foreach(string name in new[]{"low","high","step","UnderHemExit"})
                if(BitConverter.SingleToInt32Bits((float)Field(e,name)!)!=BitConverter.SingleToInt32Bits((float)Field(f,name)!))
                    throw new Exception(name);
            foreach(string name in new[]{"RearRootBarrier","inferTailCover"})
                if(!Equals(Field(e,name),Field(f,name)))throw new Exception(name);
            pairs++;
        }
    }
    public static int Main(string[] args){
        try{return Run(args);}
        catch(Exception e) when(Environment.GetEnvironmentVariable("RAY_TABLE_NEGATIVE")=="1"){
            Console.Error.WriteLine(e.Message);return 42;
        }
    }
    static int Run(string[] args){
        if(Environment.GetEnvironmentVariable("RAY_TABLE_NEGATIVE")=="1"){
            var directions=(Vector2[])typeof(GarmentEnvelope59).GetField("directions",BindingFlags.Static|BindingFlags.NonPublic)!.GetValue(null)!;
            directions[1]=new(1,0);
        }
        // INSERT_PUBLIC_MESHES
        int solved=0;
        foreach(var row in JsonDocument.Parse(File.ReadAllText(args[0])).RootElement.EnumerateArray().Take(96)){
            var points=Read(Path.Combine(args[1],row.GetProperty("result").GetString()!));
            int sides=points.Length==192?16:32;
            Compare(points,Topology(sides,points.Length/sides));solved++;
        }
        var rng=new Random(0x5EED);int random=0;
        for(int k=0;k<32;k++){
            var p=Enumerable.Range(0,24).Select(_=>new Vector3((float)rng.NextDouble()*2-1,
                (float)rng.NextDouble()*2-1,(float)rng.NextDouble()*2-1)).ToArray();
            var tri=Enumerable.Range(0,108).Select(_=>rng.Next(p.Length)).ToArray();
            Compare(p,tri);random++;
        }
        Vector3[] edge=[new(-0f,0,0),new(1f,1f,0),new(1f,1f,0),new(1e-8f,-1f,-1e-8f),new(-MathF.BitIncrement(1f),1f,MathF.BitDecrement(1f))];
        int[][] edgetris=[[],[0,1,1],[0,1,3,3,1,0,0,3,4],[1,2,4]];
        foreach(var tri in edgetris)Compare(edge,tri);
        Compare([new(-1,0,0),new(1,0,-0f),new(0,0,1)],[0,1,2]);
        Console.WriteLine(JsonSerializer.Serialize(new{publicCodeMeshes=2,solved,random,edge=edgetris.Length+1,pairs,arrays,emptyArrays,floatCells,
            tableDigest=Convert.ToHexString(hash.GetHashAndReset())}));return 0;
    }
}
