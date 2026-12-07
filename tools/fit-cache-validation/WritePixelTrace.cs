// QA overlay, compiled only in the separate measurement copy of the core.
using System;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO;
using System.Runtime.CompilerServices;
using System.Threading;

namespace SharedFigureRuntime.Contracts;
public static class WritePixelTrace {
    public sealed record Ticket(long Op, long Draft, string Address, string Key, long Epoch, int Format);
    sealed record Origin(long Draft);
    sealed record Event(long Seq, long Qpc, int Thread, string State, Ticket Ticket);
    static readonly ConditionalWeakTable<object,Origin> origins = new();
    [ThreadStatic] static long draft;
    [ThreadStatic] static Ticket worker;
    static readonly string file = Environment.GetEnvironmentVariable("FIT_WRITE_WITNESS");
    public static readonly string Run = Guid.NewGuid().ToString("N");
    static readonly ConcurrentQueue<Event> queue = new();
    static readonly AutoResetEvent wake = new(false);
    static int writer, queued, invalid;
    static long seq, nextOp, nextBeat;

    public readonly struct ViewScope : IDisposable {
        readonly long previous;
        internal ViewScope(long value) { previous = draft; draft = value; }
        public void Dispose() { draft = previous; }
    }
    public readonly struct WorkerScope : IDisposable {
        readonly Ticket previous;
        internal WorkerScope(Ticket value) { previous = worker; worker = value; }
        public void Dispose() { worker = previous; }
    }
    public static ViewScope View(long id) => new(id);
    public static ViewScope Owner(object source) => new(OriginOf(source));
    public static WorkerScope Background(Ticket value) => new(value);
    static long OriginOf(object value) => value != null && origins.TryGetValue(value,out var origin) ? origin.Draft : 0;
    static void Bind(object target,long id) {
        if (target != null && id != 0 && file != null) origins.GetValue(target,_ => new Origin(id));
    }
    public static void Capture(object value) => Bind(value,draft);
    public static void Carry(object source,object target) => Bind(target,OriginOf(source));
    public static void Dependency(string address,string key,int format) {
        if (draft != 0) Mark("dependency",new Ticket(0,draft,address,key,-1,format));
    }
    public static Ticket Issue(string address,string key,long epoch,int format) {
        if (draft == 0 || file == null) return null;
        var ticket = new Ticket(Interlocked.Increment(ref nextOp),draft,address,key,epoch,format);
        Mark("issue",ticket);
        return ticket;
    }
    public static void Commit(string state) => Mark(state,worker);
    public static void Beat() {
        if (file == null) return;
        long now=Stopwatch.GetTimestamp(), before=Interlocked.Read(ref nextBeat);
        if(now>=before && Interlocked.CompareExchange(ref nextBeat,now+Stopwatch.Frequency/4,before)==before)
            Mark("watermark",new Ticket(0,0,"","",-1,0));
    }
    public static void Mark(string state,Ticket ticket) {
        if (file == null || ticket == null || Volatile.Read(ref invalid)!=0) return;
        long now=Stopwatch.GetTimestamp();
        if (Interlocked.Increment(ref queued)>8192) {
            Interlocked.Decrement(ref queued);Volatile.Write(ref invalid,1);wake.Set();return;
        }
        queue.Enqueue(new Event(Interlocked.Increment(ref seq),now,Environment.CurrentManagedThreadId,state,ticket));
        if(Interlocked.CompareExchange(ref writer,1,0)==0)
            new Thread(Drain){IsBackground=true,Name="Fit write and pixel QA"}.Start();
        wake.Set();
    }
    static void Drain() {
        try {
            using var stream=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.Read);
            using var text=new StreamWriter(stream);
            using var process=Process.GetCurrentProcess();
            text.WriteLine("run\tpid\tfrequency\tseq\tqpc\tthread\tstate\top\tdraft\taddress\tkey\tepoch\tformat");
            for(;;) {
                while(queue.TryDequeue(out var e)) {
                    Interlocked.Decrement(ref queued);
                    var t=e.Ticket;
                    text.WriteLine(FormattableString.Invariant($"{Run}\t{process.Id}\t{Stopwatch.Frequency}\t{e.Seq}\t{e.Qpc}\t{e.Thread}\t{e.State}\t{t.Op}\t{t.Draft}\t{t.Address}\t{t.Key}\t{t.Epoch}\t{t.Format}"));
                }
                if(Volatile.Read(ref invalid)!=0){text.WriteLine("INVALID");return;}
                text.Flush();wake.WaitOne();
            }
        } catch(Exception e){Volatile.Write(ref invalid,1);Trace.TraceError(e.ToString());}
    }
}
