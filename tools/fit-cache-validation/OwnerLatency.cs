// Validation instrumentation. Loaded with FramePerf in temporary builds, never in the game.
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Runtime;
using System.Runtime.InteropServices;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;

namespace RatkinFacePlaybackTest {
    static partial class AutomaticClothingFit59 {
        internal static void ClearFixtureParts(){
            if(sheetActive.Count!=0||sheetJobs.Count!=0||sheetReplay.Count!=0)
                throw new InvalidOperationException("Fixture still has pending work");
            cache.Clear();envelopes.Clear();sources.Clear();profiles.Clear();profileKeys.Clear();
            sheetSurfaces.Clear();sheetIndices.Clear();
        }
    }
}

internal static partial class FramePerf {
    [StructLayout(LayoutKind.Sequential)]
    struct StudyClock { internal nint seconds,nanoseconds; }
    [DllImport("libc",EntryPoint="clock_gettime")] static extern int StudyTime(int id,out StudyClock clock);
    static double StudyCpu()=>OperatingSystem.IsLinux()&&StudyTime(3,out var t)==0?(long)t.seconds*1000.0+(long)t.nanoseconds/1e6:-1;
    static double WaitMs(){
        if(!OperatingSystem.IsLinux())return -1;
        try{
            var fields=File.ReadAllText("/proc/thread-self/schedstat").Split(' ');
            return long.Parse(fields[1])/1e6;
        }catch(IOException){return -1;}
    }
    static bool measureStudy;
    static double firstAccess,accessCost,accessJit,primeMs;
    static int primeHits,reads,writes;
    static double cpu,wait,jit,pjit,gcp;
    static int gen0,gen1,gen2;
    static readonly List<double[]> studyFrames=new();
    static readonly ConcurrentQueue<double[]> asyncSlices=new();
    static readonly ConcurrentDictionary<string,double[]> firstOps=new();

    static void ConfigureStudy(string mode,int verts,int period,int burst){
        if(Environment.GetEnvironmentVariable("FIT_STUDY")!="1")return;
        if(Environment.GetEnvironmentVariable("FIT_PRIME")=="1"){
            string install=PlaybackMod.Pack.RootDir,saves=Verse.GenFilePaths.SaveDataFolderPath;
            string dir=Path.Combine(Path.GetDirectoryName(install)!,"disposable-prime");
            PlaybackMod.Pack.RootDir=Path.Combine(dir,"install");Verse.GenFilePaths.SaveDataFolderPath=Path.Combine(dir,"save");
            var store=currentStore=ClothingFitCache59.Store;
            double b=Now();
            for(int pass=0;pass<2;pass++){
                SheetRun(8,verts,period,burst,false,30000,contact:mode=="sheet-contact");
                SettleSheets(store,period);store.Writer.WhenIdle().GetAwaiter().GetResult();
                if(pass==1)primeHits=diskHits;
                AutomaticClothingFit59.ClearFixtureParts();sharedSheet=null;sharedBody=null;
                ResetMeasures();
            }
            if(primeHits!=8)throw new InvalidOperationException("The disposable verified-hit prelude missed");
            // Drop the fixture reference to the disposable store and its installed parts.
            // Different roots and a distinct definition range make target rows unreachable.
            ClothingFitCache59.FixtureDropStore();
            PlaybackMod.Pack.RootDir=install;Verse.GenFilePaths.SaveDataFolderPath=saves;
            primeMs=Now()-b;
        }
        _=StudyCpu();_=WaitMs();_=JitInfo.GetCompilationTime(true);_=GC.GetTotalPauseDuration();
        measureStudy=true;firstAccess=Now();accessJit=JitInfo.GetCompilationTime(true).TotalMilliseconds;
    }
    static void StoreOpened(){
        if(!measureStudy)return;
        accessCost=Now()-firstAccess;accessJit=JitInfo.GetCompilationTime(true).TotalMilliseconds-accessJit;
    }
    static void StudyBegin(){
        if(!measureStudy)return;
        wait=WaitMs();gcp=GC.GetTotalPauseDuration().TotalMilliseconds;
        gen0=GC.CollectionCount(0);gen1=GC.CollectionCount(1);gen2=GC.CollectionCount(2);
        pjit=JitInfo.GetCompilationTime().TotalMilliseconds;jit=JitInfo.GetCompilationTime(true).TotalMilliseconds;cpu=StudyCpu();
    }
    static void StudyEnd(double begin,double end){
        if(!measureStudy)return;
        double active=StudyCpu()-cpu,ownerJit=JitInfo.GetCompilationTime(true).TotalMilliseconds-jit;
        double processJit=JitInfo.GetCompilationTime().TotalMilliseconds-pjit;
        double pause=GC.GetTotalPauseDuration().TotalMilliseconds-gcp;
        studyFrames.Add(new[]{begin-start,end-start,active,WaitMs()-wait,ownerJit,processJit,pause,
            GC.CollectionCount(0)-gen0,GC.CollectionCount(1)-gen1,GC.CollectionCount(2)-gen2});
    }
    public readonly struct StudySlice : IDisposable {
        readonly string? op;
        readonly double began,cpu0,wait0,jit0;
        internal StudySlice(string name){
            if(!measureStudy||name=="read"&&Interlocked.Increment(ref reads)!=1||name=="write"&&Interlocked.Increment(ref writes)!=1)return;
            op=name;wait0=WaitMs();jit0=JitInfo.GetCompilationTime(true).TotalMilliseconds;cpu0=StudyCpu();began=Now();
        }
        public void Dispose(){
            if(op==null)return;
            double end=Now(),spent=StudyCpu()-cpu0,j=JitInfo.GetCompilationTime(true).TotalMilliseconds-jit0;
            var row=new[]{began-start,end-start,spent,WaitMs()-wait0,j,Environment.CurrentManagedThreadId==owner?1.0:0};
            if(op=="archive")asyncSlices.Enqueue(row);else firstOps.TryAdd(op,row);
        }
    }
    static object AuditRecords(FitStore store){
        var receipts=store.ReadReceipts().OrderBy(r=>r.Slot.Id,StringComparer.Ordinal).ToArray();
        return new{count=receipts.Length,unsupported=receipts.Count(r=>!r.SupportedFormat),
            digest=Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(
                System.Text.Json.JsonSerializer.SerializeToUtf8Bytes(receipts)))};
    }
    static object? StudyReport()=>!measureStudy?null:new{
        frameColumns=new[]{"start","end","ownerCpu","ownerRunqueue","ownerJit","processJit","gcPause","gen0","gen1","gen2"},
        frames=studyFrames,sliceColumns=new[]{"start","end","cpu","runqueue","jit","onOwner"},
        firstStoreOps=firstOps,archiveSegments=asyncSlices.ToArray(),primeMs,primeHits,
        firstStoreAccessorMs=accessCost,firstStoreAccessorOwnerJit=accessJit,
        firstReadyFromStoreAccessorMs=start+firstMs-firstAccess};
}
