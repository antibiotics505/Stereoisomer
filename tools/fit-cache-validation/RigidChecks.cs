using System.Collections.Immutable;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime;
using N = System.Numerics.Vector3;

namespace UnityEngine {
    // Only ordinary float vector arithmetic and the mathematically exact identity rotation
    // are required by these authored constraints. Reject any unforeseen host operation.
    public struct Vector3(float x,float y,float z) {
        public float x=x,y=y,z=z;
        public readonly float this[int i] => i switch {0=>x,1=>y,2=>z,_=>throw new IndexOutOfRangeException()};
        public static Vector3 zero=>default;
        public static Vector3 right=>new(1,0,0);
        public static Vector3 up=>new(0,1,0);
        public static Vector3 forward=>new(0,0,1);
        public readonly float magnitude=>MathF.Sqrt(x*x+y*y+z*z);
        public readonly Vector3 normalized=>magnitude>1e-5f?this/magnitude:zero;
        public static Vector3 operator +(Vector3 a,Vector3 b)=>new(a.x+b.x,a.y+b.y,a.z+b.z);
        public static Vector3 operator -(Vector3 a,Vector3 b)=>new(a.x-b.x,a.y-b.y,a.z-b.z);
        public static Vector3 operator *(Vector3 a,float b)=>new(a.x*b,a.y*b,a.z*b);
        public static Vector3 operator /(Vector3 a,float b)=>new(a.x/b,a.y/b,a.z/b);
        public static Vector3 Cross(Vector3 a,Vector3 b)=>new(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x);
    }
    public readonly record struct Vector2(float x,float y) {
        public float magnitude=>MathF.Sqrt(x*x+y*y);
        public static Vector2 operator -(Vector2 a,Vector2 b)=>new(a.x-b.x,a.y-b.y);
    }
    public readonly struct Quaternion {
        public static Quaternion AngleAxis(float angle,Vector3 axis) =>
            angle==0 && axis.magnitude>0 ? default : throw new NotSupportedException("Identity rotation only");
        public static Vector3 operator *(Quaternion identity,Vector3 point)=>point;
    }
    public static class Mathf { public static float Lerp(float a,float b,float t)=>a+(b-a)*Math.Clamp(t,0f,1f); }
}
namespace RatkinFacePlaybackTest {
    sealed class RigidFixtureMesh { public int subMeshCount=>throw new NotSupportedException(); public int[] GetIndices(int i)=>throw new NotSupportedException(); }
    sealed class Part {
        // Only the CPU snapshot overload is used; prohibit accidentally drawing/reading host meshes.
        public UnityEngine.Vector3[] basis => throw new NotSupportedException();
        public UnityEngine.Vector3[] normals => throw new NotSupportedException();
        public int[][] Topology => throw new NotSupportedException();
        public RigidFixtureMesh mesh => throw new NotSupportedException();
    }
}

internal static class RigidChecks {
    sealed record Seen(FitOutput Geometry,GarmentEnvelope59 Envelope,WorkState State,long Start,long End,int Frame);
    static string Hash(string value)=>Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value)));
    static Geometry Box(float minY,float maxY,float front,string name) {
        var points=new N[]{
            new(-.4f,minY,-.05f),new(.4f,minY,-.05f),new(.4f,maxY,-.05f),new(-.4f,maxY,-.05f),
            new(-.4f,minY,front),new(.4f,minY,front),new(.4f,maxY,front),new(-.4f,maxY,front)};
        int[] faces=[0,2,1,0,3,2,4,5,6,4,6,7,0,1,5,0,5,4,2,3,7,2,7,6,1,2,6,1,6,5,3,0,4,3,4,7];
        return new(points,points.Select(N.Normalize),faces,name);
    }
    static (Geometry Geometry,int[] Labels) Plates(int n) {
        List<N> points=new(); List<int> triangles=new(),labels=new();
        void Grid(int id,float bottom,float top,float z) {
            int off=points.Count;
            for(int y=0;y<n;y++)for(int x=0;x<n;x++) {
                points.Add(new(-.24f+.48f*x/(n-1),bottom+(top-bottom)*y/(n-1),z));
                labels.Add(id);
            }
            for(int y=0;y<n-1;y++)for(int x=0;x<n-1;x++) {
                int p=off+y*n+x;
                triangles.AddRange(new[]{p,p+1,p+n+1,p,p+n+1,p+n});
            }
        }
        Grid(7,-.10f,.32f,.07f);Grid(19,-.45f,.08f,.08f);
        return (new(points,points.Select(_=>N.UnitZ),triangles,"grid-panels-v1"),labels.ToArray());
    }
    static double Ms(long a,long b)=>(b-a)*1000.0/Stopwatch.Frequency;
    static object Distribution(IEnumerable<double> values) {
        var a=values.Order().ToArray();
        double? Q(double q)=>a.Length==0?null:a[Math.Max(0,(int)Math.Ceiling(q*a.Length)-1)];
        return new{n=a.Length,p50=Q(.5),p95=Q(.95),p99=Q(.99),max=Q(1)};
    }
    static void Main(string[] argv) {
        string phase=argv[2];int rows=int.Parse(argv[3]),grid=int.Parse(argv[4]);
        double period=double.Parse(argv[5],System.Globalization.CultureInfo.InvariantCulture);
#if BASELINE
        var store=new FitStore(argv[1]);
#else
        var store=new FitStore(argv[0],argv[1]);
#endif
        var owner=Environment.CurrentManagedThreadId;
        RigidClothingFit59.Provider=new object();
        var kernel=new PanelFitKernel59();
        var work=new FitWork(store,kernel);
        var body=Box(-.55f,.55f,.11f,"body");
        var plates=Plates(grid);
        var inputs=new List<FitInput>();
        var startByKey=new Dictionary<string,long>();
        var visible=new Dictionary<string,Seen>();
        var tickMs=new List<double>();
        var frameIntervals=new List<double>();
        var rules=new[]{
            new RigidClothingFit59.PanelRule{id=7,angleMin=0,angleMax=0,angleStep=1,clearance=.009f},
            new RigidClothingFit59.PanelRule{id=19,angleMin=0,angleMax=0,angleStep=1,clearance=.009f,shortenToHem=true}};
        var joint=new RigidClothingFit59.JointRule{outer=7,inner=19,clearance=.014f,minOverlap=.02f,maxShift=.05f,halfWidth=.14f};
        for(int i=0;i<rows;i++) {
            string name="target"+i;
            var outfit=OutfitKey.Of("shape",new[]{"support"+i,name});
            var policy=new PanelFitKernel59.Policy(name,"v",false,.23f,plates.Labels,rules,joint);
            var lower=Box(-.38f,.42f,.13f+i*.0005f,"lower"+i);
            var input=new FitInput(kernel.CacheContract,"fixture-engine",JsonSerializer.Serialize(policy),
                outfit,plates.Geometry,body,ImmutableArray.Create(lower)){Receipt=new(new(outfit,name,"standing"),Hash(name))};
            inputs.Add(input); _=input.Key;
        }
        int frame=0;
        long begin=Stopwatch.GetTimestamp(),prev=0;
        void Available(string key,WorkResult row) {
            if(visible.ContainsKey(key))return;
            if(Environment.CurrentManagedThreadId!=owner||row.Output is not {Passed:true} fit||row.Install is not PanelFitEnvelope59 env)
                throw new Exception("Owner did not receive valid prepared geometry: "+row.State);
            visible[key]=new(fit,env.Value,row.State,startByKey[key],Stopwatch.GetTimestamp(),frame);
        }
        do {
            long t=Stopwatch.GetTimestamp();
            if(prev!=0)frameIntervals.Add(Ms(prev,t));
            prev=t; frame++;
            if(frame==1)foreach(var input in inputs) {
                startByKey[input.Key]=Stopwatch.GetTimestamp();
                if(work.Submit(input,false)!=WorkState.Queued)throw new Exception("Unexpected fixture admission failure");
            }
#if BASELINE || PREVIOUS
            work.Pump(Available);
#else
            work.Pump(Available,Available);
#endif
            tickMs.Add(Ms(t,Stopwatch.GetTimestamp()));
            if(visible.Count==rows)break;
            if(Ms(begin,t)>15000)throw new Exception("Owner never received all rigid fits");
            double delay=period-Ms(t,Stopwatch.GetTimestamp());
            if(delay>0)Thread.Sleep((int)Math.Ceiling(delay));
        } while(true);
#if !BASELINE && !PREVIOUS
        if(!store.Writer.WhenIdle().Wait(10000))throw new Exception("Writer did not drain");
#endif
        double drained=Ms(begin,Stopwatch.GetTimestamp());
        var stats=RigidPanelContact.CacheStatistics(RigidClothingFit59.Provider);
        if((phase=="cold" && (stats.Builds!=rows+1 || store.Commits!=rows)) ||
            (phase=="disk" && (stats.Builds!=0 || store.Commits!=0 || visible.Values.Any(x=>x.State!=WorkState.Disk))) ||
            GarmentEnvelope59.Builds!=rows || store.ReadReceipts().Count!=rows)
            throw new Exception($"Unexpected rigid solve/cache/install counts: {stats}, commits={store.Commits}, envelopes={GarmentEnvelope59.Builds}");
        using var bytes=new MemoryStream();using var writer=new BinaryWriter(bytes);
        float minGap=float.PositiveInfinity,minMove=float.PositiveInfinity;
        for(int i=0;i<rows;i++) {
            var r=visible[inputs[i].Key];
            var p=r.Geometry.Positions;var normal=r.Geometry.Normals;
            float gap=p[0].Z-p[grid*grid].Z;
            minGap=Math.Min(minGap,gap);
            if(gap < .0139f || p[grid*grid].Y<=plates.Geometry.Positions[grid*grid].Y+.02f)
                throw new Exception("Outer joint separation / lower hem shortening did not run");
            for(int j=0;j<p.Length;j++) {
                minMove=Math.Min(minMove,(p[j]-plates.Geometry.Positions[j]).Length());
                if(!float.IsFinite(p[j].X+p[j].Y+p[j].Z)||normal[j]!=N.UnitZ)throw new Exception("Invalid panel geometry");
                writer.Write(p[j].X);writer.Write(p[j].Y);writer.Write(p[j].Z);
                writer.Write(normal[j].X);writer.Write(normal[j].Y);writer.Write(normal[j].Z);
            }
            float radius=r.Envelope.Radius(new UnityEngine.Vector3(0,0,1));
            if(!(radius>.12f))throw new Exception("Prepared real envelope did not include the plate");
            writer.Write(radius);
        }
        if(minMove<.02f)throw new Exception("Rigid test did not deform the fixture");
        Console.WriteLine(JsonSerializer.Serialize(new{phase,rows,verticesPerFit=plates.Geometry.Positions.Length,
            trianglesPerFit=plates.Geometry.Indices.Length/3,ownerMs=Distribution(tickMs),
            actualFrameIntervalsMs=Distribution(frameIntervals),firstOwnerReadyFrame=Distribution(visible.Values.Select(x=>(double)x.Frame)),
            requestToOwnerReadyMs=Distribution(visible.Values.Select(x=>Ms(x.Start,x.End))),allVisibleMs=Ms(begin,visible.Values.Max(x=>x.End)),
            allDrainedMs=drained,depthBuilds=stats.Builds,depthReuses=stats.Hits,envelopeBuilds=GarmentEnvelope59.Builds,
            diskHits=visible.Values.Count(x=>x.State==WorkState.Disk),newRecords=store.Commits,minimumJointGap=minGap,
            minimumVertexMove=minMove,digest=Convert.ToHexString(SHA256.HashData(bytes.ToArray()))}));
    }
}
