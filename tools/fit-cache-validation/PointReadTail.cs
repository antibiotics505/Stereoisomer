// Standalone Linux evidence driver. Only the diagnostic build references Mark inside production reads.
using System.Diagnostics;
using System.Runtime;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;
using Microsoft.Win32.SafeHandles;
using SharedFigureRuntime.Contracts;

internal static class PointReadTail {
    record Sample(string Slot,string Key,int Format,string Payload,string? Basis);
    [DllImport("libc")] static extern int clock_gettime(int clock,out Clock value);
    struct Clock { public long Sec,Nano; }
    static SafeFileHandle? scheduling,io;
    static int index=-1;
    static string control="";
    const int Last=7;
    static readonly Meter[] stages=new Meter[Last+1];
    static readonly string[] names={"dispatch","openOrRent","prepareBind","sqliteStep","authenticateCopy","release","payloadHash","return"};
    record struct Meter(long Tick,long Cpu,long Runnable,long Reads,long Jit,long Pause,int Gen0,int Gen2) {
        public static Meter Now() {
            Span<byte> data=stackalloc byte[512];
            int len=RandomAccess.Read(scheduling!,data,0);
            int split=data[..len].IndexOf((byte)' ');
            if(split<0)throw new IOException("schedstat is missing");
            long runnable=Number(data[(split+1)..len]);
            len=RandomAccess.Read(io!,data,0);
            ReadOnlySpan<byte> label="read_bytes: "u8;
            split=data[..len].IndexOf(label);
            if(split<0)throw new IOException("task read_bytes is missing");
            long reads=Number(data[(split+label.Length)..len]);
            if(clock_gettime(3,out var cpu)!=0)throw new IOException("CLOCK_THREAD_CPUTIME_ID");
            return new(Stopwatch.GetTimestamp(),cpu.Sec*1000000000+cpu.Nano,runnable,reads,
                JitInfo.GetCompilationTime(true).Ticks,GC.GetTotalPauseDuration().Ticks,GC.CollectionCount(0),GC.CollectionCount(2));
        }
        static long Number(ReadOnlySpan<byte> source) {
            long v=0;int i=0;
            while(i<source.Length&&source[i]>=(byte)'0'&&source[i]<=(byte)'9')v=checked(v*10+source[i++]-(byte)'0');
            if(i==0)throw new InvalidDataException("Kernel counter parse failed");
            return v;
        }
        public object Since(Meter before) => new {
            wallMs=Stopwatch.GetElapsedTime(before.Tick,Tick).TotalMilliseconds,
            cpuMs=(Cpu-before.Cpu)/1e6,runnableMs=(Runnable-before.Runnable)/1e6,
            blockReadBytes=Reads-before.Reads,jitMs=(Jit-before.Jit)/10000.0,gcMs=(Pause-before.Pause)/10000.0,
            gen0=Gen0-before.Gen0,gen2=Gen2-before.Gen2};
    }
    // The probes mark the beginning of each consecutive segment inside the same read.
    public static void Mark(int phase) {
        if(index<0)return;
        stages[phase]=Meter.Now();
        if(phase!=3||index!=31)return;
        if(control=="sleep")Thread.Sleep(45);
        if(control=="collect")GC.Collect(2,GCCollectionMode.Forced,true,true);
    }
    static object Pass(FitCacheDatabaseV2 db,Sample[] rows,bool diagnostic,string intervention) {
        var process=Process.GetCurrentProcess();
        var ticks=new long[rows.Length];
        var kept=new List<(int Index,long Duration,Meter[] Parts,Meter End)>();
        long start=Stopwatch.GetTimestamp();var cpu=process.TotalProcessorTime;
        long allocated=GC.GetTotalAllocatedBytes(true);
        control=intervention;
        for(int i=0;i<rows.Length;i++) {
            var row=rows[i];
            if(diagnostic){index=i;stages[0]=Meter.Now();}
            long t=Stopwatch.GetTimestamp();
            var data=db.ReadCurrentOnWorker(row.Slot,row.Key,row.Format,out var epoch,out var basis,CancellationToken.None);
            long dt=Stopwatch.GetTimestamp()-t;
            ticks[i]=dt;
            if(diagnostic){
                var end=Meter.Now();
                bool retain=kept.Count<16||dt>kept.Min(w=>w.Duration)||i==31;
                if(retain){
                    kept.Add((i,dt,(Meter[])stages.Clone(),end));
                    if(kept.Count>18){
                        var discard=kept.Where(w=>w.Index!=0&&w.Index!=31).MinBy(w=>w.Duration);
                        kept.Remove(discard);
                    }
                }
                index=-1;
            }
            if(epoch!=0||data==null||Convert.ToHexString(SHA256.HashData(data))!=row.Payload||
               (basis==null?null:Convert.ToHexString(SHA256.HashData(basis)))!=row.Basis)
                throw new InvalidDataException("Published payload or basis check failed at "+i);
        }
        index=-1;control="";
        var wall=Stopwatch.GetElapsedTime(start).TotalMilliseconds;
        process.Refresh();
        object Detail((int Index,long Duration,Meter[] Parts,Meter End) w) {
            var pieces=new Dictionary<string,object>();
            for(int j=0;j<=Last;j++)pieces[names[j]]=(j<Last?w.Parts[j+1]:w.End).Since(w.Parts[j]);
            return new {index=w.Index,slot=rows[w.Index].Slot,total=w.End.Since(w.Parts[0]),pieces};
        }
        return new {tickFrequency=Stopwatch.Frequency,ticks,firstMs=1000d*ticks[0]/Stopwatch.Frequency,
            wallMs=wall,processCpuMs=(process.TotalProcessorTime-cpu).TotalMilliseconds,peakRss=process.PeakWorkingSet64,
            allocated=GC.GetTotalAllocatedBytes(true)-allocated,slow=kept.OrderByDescending(w=>w.Duration).Select(Detail).ToArray()};
    }
    static void Main(string[] args) {
        var rows=JsonSerializer.Deserialize<Sample[]>(File.ReadAllText(args[1]))!;
        bool observed=args[2]=="diagnostic";
        if(observed){
            scheduling=File.OpenHandle("/proc/thread-self/schedstat");io=File.OpenHandle("/proc/thread-self/io");_=Meter.Now();
        }
        if(args.Length>4) {
            var otherRows=JsonSerializer.Deserialize<Sample[]>(File.ReadAllText(args[5]))!;
            _=Pass(new FitCacheDatabaseV2(args[4]),otherRows,false,"");
        }
        var db=new FitCacheDatabaseV2(args[0]);
        var first=Pass(db,rows,observed,args[3]);var warm=Pass(db,rows,observed,"");
        Console.WriteLine(JsonSerializer.Serialize(new {first,warm}));
    }
}
