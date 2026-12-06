// Test-only adapters for the public fit routines. No host renderer, files or assets.
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;
using UnityEngine;

namespace UnityEngine {
    public struct Vector3(float x, float y, float z) {
        public float x=x, y=y, z=z;
        public static Vector3 zero => default;
        public static Vector3 up => new(0,1,0);
        public static Vector3 right => new(1,0,0);
        public static Vector3 forward => new(0,0,1);
        public readonly float sqrMagnitude => x*x+y*y+z*z;
        public readonly float magnitude => MathF.Sqrt(sqrMagnitude);
        public readonly Vector3 normalized => magnitude > 1e-5f ? this/magnitude : zero;
        public static Vector3 operator +(Vector3 a, Vector3 b) => new(a.x+b.x,a.y+b.y,a.z+b.z);
        public static Vector3 operator -(Vector3 a, Vector3 b) => new(a.x-b.x,a.y-b.y,a.z-b.z);
        public static Vector3 operator *(Vector3 a, float b) => new(a.x*b,a.y*b,a.z*b);
        public static Vector3 operator *(float b, Vector3 a) => a*b;
        public static Vector3 operator /(Vector3 a, float b) => new(a.x/b,a.y/b,a.z/b);
        public static Vector3 Cross(Vector3 a, Vector3 b) => new(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x);
        public static float Dot(Vector3 a, Vector3 b) => a.x*b.x+a.y*b.y+a.z*b.z;
        public static Vector3 Lerp(Vector3 a,Vector3 b,float t) => a+(b-a)*Math.Clamp(t,0f,1f);
    }
    public readonly record struct Vector2(float x,float y);
    public sealed class Mesh {
        internal int[] triangles=[];
        public int subMeshCount => 1;
        public string name="";
        public Vector2[] uv=[], uv2=[];
        public int[] GetIndices(int sub) => triangles;
        public void GetTriangles(List<int> output,int sub) { output.Clear(); output.AddRange(triangles); }
        public Bounds bounds;
    }
    public struct Bounds { public Vector3 size; }
}

namespace Verse {
    public static class GenFilePaths { public static string SaveDataFolderPath=""; }
    public static class GenCommandLine { public static bool CommandLineArgPassed(string name) => name=="ratkinautofit59"; }
    public static class UnityData {
        public static int Owner;
        public static bool IsInMainThread => Environment.CurrentManagedThreadId == Owner;
    }
    public static class Log { public static void Warning(string message) { if (Environment.GetEnvironmentVariable("FIT_FIXTURE_LOG")=="1") Console.Error.WriteLine(message); } }
}
namespace IsoRim { public sealed class Api { } }

namespace RatkinFacePlaybackTest {
    static class PlaybackMod {
        public sealed class PackInfo { public string RootDir=""; }
        public static readonly PackInfo Pack=new();
    }
    sealed class MeshInfo { public string name="",anchor=""; }
    sealed class Part {
        public Vector3[] basis, normals;
        public int[] materialIds=[0];
        public string anchor="body";
        public Mesh mesh;
        internal readonly float fixtureRadius;
        // The fixture registers immutable loaded meshes in memory.
        public Part(string path,MeshInfo info) { throw new NotSupportedException(); }
        public Part(Vector3[] p,Vector3[] n,float radius){
            basis=p; normals=n; fixtureRadius=radius;
            mesh=new(){name="fixture",triangles=Enumerable.Range(0,p.Length-p.Length%3).ToArray(),
                bounds=new(){size=new(radius*2,1,radius*2)}};
        }
        public Part(Part source,Vector3[] p,Vector3[] n,string name) {
            basis=p;normals=n;fixtureRadius=source.fixtureRadius;
            mesh=new(){name=name,triangles=source.mesh.triangles,bounds=source.mesh.bounds,uv=source.mesh.uv,uv2=source.mesh.uv2};
        }
        public IReadOnlyList<int[]> Topology => new[]{mesh.triangles};
        public bool SameImmutableTopology(Part other) => ReferenceEquals(mesh.triangles,other.mesh.triangles);
    }
    sealed class GarmentEnvelope59 {
        readonly float radius;
        public GarmentEnvelope59(Part part,bool coveredTailRoot=false,bool rearRootBarrier=false,bool fitSurface=false) => radius=part.fixtureRadius;
        public GarmentEnvelope59(Vector3[] p,int[] indices,bool covered,bool rear,bool surface,CancellationToken token)
            => radius=p[0].z;
        public float SurfaceRadius(Vector3 point) => radius;
        public float Radius(Vector3 point) => radius;
    }
    static class ApparelAssetRows59 {
        public static void Read(string pack,string path,Action<JsonElement> process) => throw new NotSupportedException();
    }
    static class RigidClothingFit59 {
        public sealed class PanelRule { public int axis,sign,id; public float angleMin,angleMax,angleStep; public string pivot=""; }
        public sealed class JointRule { public int outer,inner; }
        public sealed class Labels { public string sourceSHA256=""; public int[] panels=[]; }
        public static (bool pass,string reason,object[] poses,Vector3[] positions,Vector3[] normals)
            Fit(Part source,int[] ids,Part body,IReadOnlyList<Part> lower,PanelRule[] rules,JointRule joint)
            => throw new NotSupportedException();
    }
    internal sealed partial class PanelFitKernel59 {
        internal const string Revision="fixture-panel";
        internal sealed record Policy(string Target,string Variant,bool Covered,float MaxMove,int[] Labels,
            RigidClothingFit59.PanelRule[] Rules,RigidClothingFit59.JointRule Joint);
        internal static System.Numerics.Vector3 ToNumber(Vector3 v)=>new(v.x,v.y,v.z);
        internal static Vector3 ToGame(System.Numerics.Vector3 v)=>new(v.X,v.Y,v.Z);
    }
    static class ClothingWarmMenu59 {
        // The benchmark submits its deterministic stream to the real detached FitWork directly.
        internal static WorkState EnqueueRuntime(FitInput input,Action<WorkResult> callback) => throw new NotSupportedException();
    }
    static partial class AutomaticClothingFit59 {
        internal static void SetSheet(string def,Part source){
            profiles[def]=new(){mode="drape",defName=def,fixedAbove=.95f,freeBelow=.2f,clearance=.006f,
                maxMove=.24f,maxStretch=1.6f,coveredTailRoot=true};
            sources[(def,"shape")]=source;
            profileKeys[(def,"shape")]="fixture-profile-v1";
        }
        internal static void DropOwnerFits() => cache.Clear();
    }
}

namespace SharedFigureRuntime.Contracts {
    public static class ApparelContactV1 {
        public static (Vector3[],Vector3[],bool,string,float,float,int) FitSoft(Vector3[] p,Vector3[] n,int[] tris,
            Func<Vector3,float> surface,Func<Vector3,float> source,Func<Vector3,float> support,float fixedAbove,
            float clearance,float radius,float maxMove,float maxStretch) =>
            SharedFigureRuntime.SoftLayerContact.Fit(p,n,tris,surface,source,support,fixedAbove,clearance,radius,maxMove,maxStretch);
    }
}
