// Compiled into the Linux validation process only. The unmodified comparison uses the original executable.
using Microsoft.Win32.SafeHandles;
using System.Buffers.Text;
using System.Diagnostics;
using System.Runtime.InteropServices;

internal static partial class FramePerf {
    internal enum TailSite { Arrival, Pump, ReplayCount, CallbackLoop, Admissions, Draw,
        Remember, RememberValidation, HistoryMonitor, HistoryBody, Fit, TraceEnqueue,
        ReturnState, RegisterKey, InstallBasis, SqlOpen, SqlStep }
    readonly record struct TailEvent(int Frame,int Id,TailSite Site,double Began,double Ended,double Cpu);
    static readonly List<TailEvent> tailEvents=new(16384);
    static readonly List<long[]> tailOs=new(1024);
    static readonly string tailControl=Environment.GetEnvironmentVariable("TAIL_SITE_CONTROL")??"natural";
    static bool tailActive, controlUsed;
    static int drawId=-1;
    static SafeFileHandle? schedInfo,ioInfo;
    static long[] osBefore=new long[9];
    static string? trialFile;
    static byte[]? testBytes;
    static int injectionFrame=-1;
    static double injectionStart,injectionEnd,injectionCpu;
    static void PrepareTail(){
        if(!OperatingSystem.IsLinux())throw new PlatformNotSupportedException("Requires Linux thread counters");
        schedInfo=File.OpenHandle("/proc/thread-self/schedstat");
        ioInfo=File.OpenHandle("/proc/thread-self/io");
        if(tailControl=="write-remember"){
            trialFile=Path.Combine(Path.GetDirectoryName(currentStore!.DirectoryPath)!,"tail-control.tmp");
            File.WriteAllBytes(trialFile,[]);
            testBytes=new byte[262144];new Random(194).NextBytes(testBytes);
        }
        ReadTailOs(osBefore);
    }
    // Read the current owner task's already-open proc descriptors. No managed text conversion.
    static long Number(ReadOnlySpan<byte> text){
        if(!Utf8Parser.TryParse(text,out long value,out _))throw new IOException("Invalid Linux task counter");
        return value;
    }
    static void ReadTailOs(long[] v){
        Span<byte> buf=stackalloc byte[512];
        int n=RandomAccess.Read(schedInfo!,buf,0);
        var row=buf[..n];int space=row.IndexOf((byte)' ');
        if(space<0)throw new IOException("schedstat returned no runnable-delay counter");
        v[0]=Number(row[(space+1)..]);
        n=RandomAccess.Read(ioInfo!,buf,0);row=buf[..n];
        // /proc/<tid>/io may be kernel-dependent, so check its field names.
        int mask=0;
        while(!row.IsEmpty){
            int line=row.IndexOf((byte)'\n');var field=line<0?row:row[..line];
            int sep=field.IndexOf((byte)':');if(sep<0)throw new IOException("Invalid proc io");
            var key=field[..sep];
            int i=key.SequenceEqual("rchar"u8)?1:key.SequenceEqual("wchar"u8)?2:key.SequenceEqual("syscr"u8)?3:
                key.SequenceEqual("syscw"u8)?4:key.SequenceEqual("read_bytes"u8)?5:key.SequenceEqual("write_bytes"u8)?6:0;
            if(i>0){v[i]=Number(field[(sep+2)..]);mask|=1<<i;}
            row=line<0?default:row[(line+1)..];
        }
        if(mask!=126)throw new IOException("Incomplete proc io");
        Usage u;if(GetUsage(1,out u)!=0)throw new IOException("getrusage(RUSAGE_THREAD)");
        v[7]=u.Voluntary;v[8]=u.Involuntary;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Usage {
        public long UserS,UserUs,SystemS,SystemUs,MaxRss,IxRss,IdRss,IsRss,MinFault,MajFault,Swap,
            BlocksIn,BlocksOut,Sent,Recv,Signals,Voluntary,Involuntary;
    }
    [DllImport("libc",EntryPoint="getrusage")]static extern int GetUsage(int who,out Usage usage);
    static void StartTailFrame(){
        ReadTailOs(osBefore);
        tailActive=true;
    }
    static void StopTailFrame(){
        tailActive=false;
        var v=new long[9];ReadTailOs(v);for(int i=0;i<v.Length;i++)v[i]-=osBefore[i];
        tailOs.Add(v);
    }
    internal readonly struct TailClock:IDisposable {
        readonly int idx;
        readonly bool active;
        readonly double t,c;
        readonly TailSite site;
        internal TailClock(TailSite s){
            active=Environment.CurrentManagedThreadId==owner&&tailActive;
            site=s;idx=drawId;
            if(!active)return;
            t=Now();c=ThreadCpuMs();
        }
        public void Dispose(){
            if(!active)return;
            double cpu=ThreadCpuMs()-c, end=Now();
            if(site==TailSite.TraceEnqueue&&tailControl=="blind-enqueue")return;
            tailEvents.Add(new(frame,idx,site,t,end,cpu));
        }
    }
    internal static TailClock At(TailSite site)=>new(site);
    static void Controlled(TailSite site){
        if(!tailActive||controlUsed||frame<3||Environment.CurrentManagedThreadId!=owner||drawId<0)return;
        if(!(site==TailSite.TraceEnqueue && tailControl is "cpu-enqueue" or "blind-enqueue") &&
           !(site==TailSite.Remember && tailControl is "wait-remember" or "write-remember" or "cpu-remember"))return;
        controlUsed=true;injectionFrame=frame;injectionStart=Now();double before=ThreadCpuMs();
        if(tailControl=="wait-remember")Thread.Sleep(35);
        else if(tailControl=="write-remember"){
            using var f=new FileStream(trialFile!,FileMode.Open,FileAccess.Write,FileShare.Read);
            f.Write(testBytes!);f.Flush(true);
        }else {while(ThreadCpuMs()-before<25)Thread.SpinWait(64);}
        injectionCpu=ThreadCpuMs()-before;injectionEnd=Now();
    }
    static object TailResult(){
        schedInfo!.Dispose();ioInfo!.Dispose();if(trialFile!=null)File.Delete(trialFile);
        return new {mode=tailControl,sites=Enum.GetNames<TailSite>(),events=tailEvents.Select(e=>new[]{
            (double)e.Frame,e.Id,(double)e.Site,e.Began,e.Ended,e.Cpu}),os=tailOs,
            osColumns=new[]{"runqueueNs","rchar","wchar","syscr","syscw","read_bytes","write_bytes","voluntary","involuntary"},
            injectionFrame,injectionStart,injectionEnd,injectionCpu};
    }
}
