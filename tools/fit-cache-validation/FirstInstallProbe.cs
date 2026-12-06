using System.Diagnostics;
using System.Reflection;
using System.Runtime.CompilerServices;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;

internal static partial class FramePerf {
    static readonly string intervention=Environment.GetEnvironmentVariable("FIT_FIRST_INSTALL")??"instrumented";
    static readonly ManualResetEventSlim allowWriter=new(false);
    static int precompiled,firstWrite,firstCtor,releasedAtCount=-1;
    static double prepareMs,prepareJit,heldWriterMs,startWrite=-1,endWrite=-1;
    static bool noGc;
    static long gc0;
    static double forcedGcMs,addedGeometryMs;
    static void BeforeFirstRun(){
        if(intervention!="prepare-methods")return;
        double began=Now(),j=System.Runtime.JitInfo.GetCompilationTime(true).TotalMilliseconds;
        Type[] owners=[typeof(FramePerf),typeof(AutomaticClothingFit59),typeof(GarmentEnvelope59),typeof(Part),
            typeof(ClothingFitCache59),typeof(FitStore),typeof(FitWriteQueue),typeof(LayerLifetime)];
        foreach(var type in typeof(FramePerf).Assembly.GetTypes()){
            Type root=type;while(root.DeclaringType!=null)root=root.DeclaringType;
            if(!owners.Contains(root)||type.ContainsGenericParameters)continue;
            const BindingFlags flags=BindingFlags.Instance|BindingFlags.Static|BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.DeclaredOnly;
            foreach(var method in type.GetMethods(flags).Cast<MethodBase>().Concat(type.GetConstructors(flags))){
                if(method.IsAbstract||method.ContainsGenericParameters||method.GetMethodBody()==null)continue;
                RuntimeHelpers.PrepareMethod(method.MethodHandle);precompiled++;
            }
        }
        prepareMs=Now()-began;prepareJit=System.Runtime.JitInfo.GetCompilationTime(true).TotalMilliseconds-j;
    }
    static void StartFirstCounters(){
        if(intervention=="no-collections"){
            noGc=GC.TryStartNoGCRegion(384L*1024*1024,128L*1024*1024,disallowFullBlockingGC:false);
            if(!noGc)throw new Exception("Runtime declined no-GC interval");
        }
        gc0=GC.CollectionCount(0);
    }
    static void InFirstFrame(int tick){
        if(intervention!="forced-gc"||tick!=0)return;
        var began=Now();GC.Collect(2,GCCollectionMode.Forced,blocking:true,compacting:true);
        forcedGcMs=Now()-began;
    }
    internal static void BeforeGeom(){
        if(intervention!="geometry-control"||Interlocked.Exchange(ref firstCtor,1)!=0)return;
        if(Environment.CurrentManagedThreadId!=owner)throw new Exception("Geometry control off owner");
        var began=Now();
        while(Now()-began<30)Thread.SpinWait(32);
        addedGeometryMs=Now()-began;
    }
    static void EndFirstFrame(){
        if(count>0&&releasedAtCount<0){releasedAtCount=count;allowWriter.Set();}
    }
    public readonly struct FirstWriteTiming:IDisposable {
        readonly bool trace;
        internal FirstWriteTiming(bool first){
            trace=first;if(!trace)return;
            if(Environment.CurrentManagedThreadId==owner)throw new Exception("Writer on owner");
            startWrite=Now();
            if(intervention=="writer-control"){
                // The real persist still runs on this worker. Refuse it before first redraw.
                if(!allowWriter.Wait(TimeSpan.FromSeconds(15)))throw new TimeoutException("Writer blocked first redraw");
                Thread.Sleep(80);
            }
            heldWriterMs=Now()-startWrite;
        }
        public void Dispose(){if(trace)endWrite=Now();}
    }
    public static FirstWriteTiming BeginWrite()=>new(Interlocked.Exchange(ref firstWrite,1)==0);
    static object FirstReport(){
        int changes=GC.CollectionCount(0)-(int)gc0;
        if(noGc)GC.EndNoGCRegion();
        return new{intervention,precompiled,prepareMs,prepareJit,noGc,changes,forcedGcMs,addedGeometryMs,
            firstWriteBeganMs=startWrite-start,firstWriteEndedMs=endWrite-start,heldWriterMs,releasedAtCount};
    }
}
