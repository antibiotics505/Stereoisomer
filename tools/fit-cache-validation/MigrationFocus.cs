// Benchmark only. The real title-menu StartMigration call and the historical archive
// rendezvous run in separate processes. Nothing here changes a mod's scheduling policy.
using System.Collections.Concurrent;
using System.Runtime;
using System.Runtime.InteropServices;
using RatkinFacePlaybackTest.ClothingCache;

namespace RatkinFacePlaybackTest.ClothingCache {
    public sealed partial class FitStore {
        internal Task FixtureMigrationCompletion()=>migration??Task.CompletedTask;
    }
}

internal static partial class FramePerf {
    static string? focusMode;
    static FitStore? focusStore;
    static Task? actualMigration;
    static double launchAt=-1,launchEnd=-1,doneAt=-1;
    static readonly string[] ioKeys={"rchar","wchar","syscr","syscw","read_bytes","write_bytes","cancelled_write_bytes"};
    [ThreadStatic] static int segmentDepth;
    [ThreadStatic] static int readDepth;
    internal readonly struct ReadRegion:IDisposable {
        public ReadRegion(){readDepth++;}
        public void Dispose()=>readDepth--;
    }
    internal static ReadRegion EnterSheetRead()=>new();
    static readonly ConcurrentQueue<(double Start,double End,double Cpu,double Jit,long[] Io,double RunQueue)> workerSegments=new();
    static readonly ConcurrentQueue<(string Name,double Start,double End,double Cpu,double Jit,double Exclusive,bool OnOwner)> ownerDetails=new();
    static readonly List<double[]> focusFrames=new();
    static int imported;
    static double beforeRunqueue;
    static bool activeFocus=>focusMode!=null;

    static bool ConfigureFocus(string[] args,FitStore store){
        if(args[0] is not ("sheet-focus-auto" or "sheet-focus-control" or "sheet-with-migration"))return false;
        focusMode=args[0];focusStore=store;
        _=RuntimeCounters.Read();_=QueueMs();
        return focusMode!="sheet-with-migration"; // Keep the unmodified historical gate for direct calls.
    }
    static void StartAuto(){
        if(frame!=0||focusMode!="sheet-focus-auto")return;
        launchAt=Now();
        using(FocusStage("launchStartMigration"))focusStore!.StartMigration();
        launchEnd=Now();
        actualMigration=focusStore.FixtureMigrationCompletion();
        _=actualMigration.ContinueWith(_=>Volatile.Write(ref doneAt,Now()),CancellationToken.None,
            TaskContinuationOptions.ExecuteSynchronously,TaskScheduler.Default);
    }
    static bool ExtendTail()=>activeFocus&&(frame<48 || actualMigration is {IsCompleted:false} ||
        maintenance is {FixtureDone:false});
    static double QueueMs(){
        if(!OperatingSystem.IsLinux())return -1;
        try{return long.Parse(File.ReadAllText("/proc/thread-self/schedstat").Split(' ')[1])/1e6;}
        catch(IOException){return -1;}
    }
    static long[] ReadIo(){
        var counters=Enumerable.Repeat(-1L,ioKeys.Length).ToArray();
        if(!OperatingSystem.IsLinux())return counters;
        foreach(var line in File.ReadLines("/proc/thread-self/io")){
            var pos=line.IndexOf(':');int idx=Array.IndexOf(ioKeys,line[..pos]);
            if(idx>=0)counters[idx]=long.Parse(line[(pos+1)..]);
        }
        return counters;
    }
    static void BeforeFocusFrame(){
        if(!activeFocus)return;
        beforeRunqueue=QueueMs();BeginRuntimeCounters();
    }
    static void AfterFocusFrame(double a,double b){
        if(!activeFocus)return;
        EndRuntimeCounters(a,b);
        var current=QueueMs();
        focusFrames.Add(new[]{a,b,b-a,runtimeFrames[^1][2],runtimeFrames[^1][3],runtimeFrames[^1][4],
            runtimeFrames[^1][5],runtimeFrames[^1][6],runtimeFrames[^1][7],runtimeFrames[^1][8],
            runtimeFrames[^1][9],runtimeFrames[^1][10],current<0||beforeRunqueue<0?-1:current-beforeRunqueue});
    }
    internal readonly struct WorkerSegment:IDisposable {
        readonly long[]? io;
        readonly bool wasMaintenance,enabled;
        readonly double begin,cpu,jit,runqueue;
        internal WorkerSegment(bool on){
            enabled=on;
            if(!on||segmentDepth++!=0)return;
            wasMaintenance=maintenanceThread;maintenanceThread=true;
            io=ReadIo();runqueue=QueueMs();cpu=ThreadCpuMs();jit=JitInfo.GetCompilationTime(true).TotalMilliseconds;begin=Now();
        }
        public void Dispose(){
            if(!enabled||--segmentDepth!=0||io==null)return;
            var end=Now();double c=ThreadCpuMs(),j=JitInfo.GetCompilationTime(true).TotalMilliseconds,r=QueueMs();
            var diff=ReadIo();for(int n=0;n<diff.Length;n++)diff[n]=io[n]<0?-1:diff[n]-io[n];
            workerSegments.Enqueue((begin,end,cpu<0?-1:c-cpu,j-jit,diff,runqueue<0?-1:r-runqueue));
            maintenanceThread=wasMaintenance;
        }
    }
    internal static WorkerSegment ArchiveSegment()=>new(activeFocus);
    internal static IEnumerable<int> TrackArchiveGroups(IEnumerable<int> groups){
        using var cursor=groups.GetEnumerator();
        while(true){
            bool next;
            using(ArchiveSegment())next=cursor.MoveNext();
            if(!next)yield break;
            yield return cursor.Current;
        }
    }
    [ThreadStatic]static Stage? parentStage;
    sealed class Stage{
        public required string Name;
        public Stage? Parent;
        public double Start,Cpu,Jit,Children;
        public bool OnOwner;
    }
    internal readonly struct FocusProbe:IDisposable {
        readonly Stage? s;
        internal FocusProbe(string n){
            s=null;
            bool onOwner=Environment.CurrentManagedThreadId==owner;
            if(!activeFocus||!onOwner&&!maintenanceThread&&n!="prepareSheetPublication")return;
            if(!onOwner&&!maintenanceThread)n="sheetWorker."+n;
            s=new(){Name=n,Parent=parentStage,Start=Now(),Cpu=ThreadCpuMs(),Jit=JitInfo.GetCompilationTime(true).TotalMilliseconds,OnOwner=onOwner};parentStage=s;
        }
        public void Dispose(){
            if(s==null)return;
            double end=Now(),d=end-s.Start;
            parentStage=s.Parent;if(s.Parent!=null)s.Parent.Children+=d;
            ownerDetails.Enqueue((s.Name,s.Start,end,s.Cpu<0?-1:ThreadCpuMs()-s.Cpu,JitInfo.GetCompilationTime(true).TotalMilliseconds-s.Jit,
                Math.Max(0,d-s.Children),s.OnOwner));
        }
    }
    internal static FocusProbe FocusStage(string label)=>new(label);
    internal static void ObservedImport(){if(maintenanceThread)Interlocked.Increment(ref imported);}
    static object? FocusReport(){
        if(!activeFocus)return null;
        actualMigration?.GetAwaiter().GetResult();
        var segments=workerSegments.OrderBy(i=>i.Start).ToArray();
        var report=ownerDetails.ToArray();
        var detail=report.Select(d=>new object[]{d.Name,d.Start-start,d.End-start,d.Cpu,d.Jit,d.Exclusive,d.OnOwner}).ToArray();
        var marked=samples.Where(s=>s.Name.StartsWith("maintenance.",StringComparison.Ordinal)||
            s.Name.StartsWith("reader.",StringComparison.Ordinal)).ToArray();
        return new{mode=focusMode,imported,launchMs=launchAt<0?(double?)null:launchAt-start,
            launchReturnedMs=launchEnd<0?(double?)null:launchEnd-start,asyncCompletedMs=doneAt<0?(double?)null:doneAt-start,
            ioColumns=ioKeys,workerColumns=new[]{"startMs","endMs","cpuMs","jitMs","runqueueMs","ioDelta"},
            workerSegments=segments.Select(s=>new object[]{s.Start-start,s.End-start,s.Cpu,s.Jit,s.RunQueue,s.Io}),
            frameColumns=new[]{"startMs","endMs","wallMs","cpuMs","ownerJitMs","processJitMs","ownerMethods","gcPauseMs","G0","G1","G2","ownerAllocated","runqueueMs"},
            frames=focusFrames.Select(s=>new[]{s[0]-start,s[1]-start}.Concat(s.Skip(2)).ToArray()),
            stageColumns=new[]{"name","startMs","endMs","cpuMs","jitMs","exclusiveMs","onOwner"},stages=detail,
            observedOperations=marked.GroupBy(s=>s.Name).ToDictionary(g=>g.Key,g=>new{count=g.Count(),wallMs=g.Sum(s=>s.Ms)}),
            foregroundReadWindows=samples.Where(e=>e.Name=="sheetReadWorker").Select(e=>new[]{e.Start-start,e.Start+e.Ms-start}),
            renderOpportunities=samples.Where(e=>e.Owner&&e.Name is "ownerSheetFit" or "ownerSheetRedraw" or "ownerSheetPump").Select(e=>new object[]{e.Name,e.Start-start,e.Start+e.Ms-start})};
    }
}
