// Included only in the public source benchmark. One owner = the process main thread.
using System.Diagnostics;
using System.Runtime;
using System.Runtime.InteropServices;

internal static partial class FramePerf {
    [StructLayout(LayoutKind.Sequential)]
    struct Timespec { public nint Seconds, Nanoseconds; }
    [DllImport("libc", EntryPoint = "clock_gettime")]
    static extern int ClockGetTime(int clockId, out Timespec time);

    static double ThreadCpuMs(){
        // Linux CLOCK_THREAD_CPUTIME_ID. Absence is recorded rather than substituting process CPU.
        if (!OperatingSystem.IsLinux() || ClockGetTime(3,out var t)!=0) return -1;
        return (long)t.Seconds*1000.0+(long)t.Nanoseconds/1e6;
    }

    readonly record struct RuntimeCounters(double Cpu,double OwnerJit,double ProcessJit,long OwnerMethods,
        double Pause,int Gen0,int Gen1,int Gen2,long Bytes) {
        public static RuntimeCounters Read()=>new(ThreadCpuMs(),JitInfo.GetCompilationTime(true).TotalMilliseconds,
            JitInfo.GetCompilationTime().TotalMilliseconds,JitInfo.GetCompiledMethodCount(true),
            GC.GetTotalPauseDuration().TotalMilliseconds,GC.CollectionCount(0),GC.CollectionCount(1),
            GC.CollectionCount(2),GC.GetAllocatedBytesForCurrentThread());
    }
    static RuntimeCounters first;
    static readonly List<double[]> runtimeFrames=new();
    static void BeginRuntimeCounters()=>first=RuntimeCounters.Read();
    static void EndRuntimeCounters(double startMs,double endMs){
        var end=RuntimeCounters.Read();
        runtimeFrames.Add(new[]{startMs,endMs,first.Cpu<0?-1:end.Cpu-first.Cpu,end.OwnerJit-first.OwnerJit,
            end.ProcessJit-first.ProcessJit,end.OwnerMethods-first.OwnerMethods,end.Pause-first.Pause,
            end.Gen0-first.Gen0,end.Gen1-first.Gen1,end.Gen2-first.Gen2,(double)(end.Bytes-first.Bytes)});
    }
    static object RuntimeReport(){
        var active=runtimeFrames.Take(activeFrames).ToArray();
        return new{frames=runtimeFrames,columns=new[]{"startMs","endMs","ownerCpuMs","ownerJitMs","processJitMs",
            "ownerCompiledMethods","processGcPauseMs","gen0","gen1","gen2","ownerAllocatedBytes"},
            ownerCpuMs=Summary(active.Select(s=>s[2])),ownerJitMs=Summary(active.Select(s=>s[3])),
            processGcPauseMs=Summary(active.Select(s=>s[6])),
            stageNames=samples.Select(s=>s.Name).Distinct().Order().ToArray(),
            // Inclusive parent and child spans overlap. Wall time is process-monotonic.
            spans=samples.Select(s=>new object[]{s.Name,s.Owner,s.Start,s.Ms}).ToArray()};
    }
}
