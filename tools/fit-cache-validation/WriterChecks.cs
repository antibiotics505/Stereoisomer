using System.Collections.Concurrent;
using System.Collections.Immutable;
using System.Numerics;
using System.Diagnostics;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime.Contracts;

internal static class WriterChecks {
    static void Check(bool ok,string message){if(!ok)throw new InvalidOperationException(message);}
    static T Await<T>(Task<T> job)=>job.WaitAsync(TimeSpan.FromSeconds(5)).GetAwaiter().GetResult();

    // A deterministic lock holder exercises the same exception caught for SQLITE_BUSY and SQLITE_LOCKED.
    // This isolates FIFO/backpressure; the frame harness separately takes a real SQLite writer lock.
    internal static void Run(FitStore? store=null){
        var queue=new FitWriteQueue(countBudget:4,byteBudget:400);
        var order=new ConcurrentQueue<string>();
        using var locked=new ManualResetEventSlim();
        using var release=new ManualResetEventSlim();
        int attempts=0;
        bool Held(CancellationToken token){
            bool first=Interlocked.Increment(ref attempts)==1;
            locked.Set();
            if(first||!release.IsSet)throw new FitCacheBusyException("fixture owns writer lock");
            order.Enqueue("A");return true;
        }
        Func<CancellationToken,bool> Append(string label)=>_=>{order.Enqueue(label);return true;};
        Check(queue.TryEnqueue("slot","A",0,100,Held,out var a)==FitWriteAdmission.Accepted,"first");
        Check(locked.Wait(5000),"writer did not start");
        Check(queue.TryEnqueue("slot","A",0,100,Held,out var same)==FitWriteAdmission.Joined&&ReferenceEquals(a,same),"pending duplicate");
        Check(queue.TryEnqueue("slot","B",0,90,Append("B"),out var b)==FitWriteAdmission.Accepted,"second");
        Check(queue.TryEnqueue("slot","A",0,105,Append("A"),out var again)==FitWriteAdmission.Accepted&&!ReferenceEquals(a,again),"ABA swallowed latest A");
        Check(queue.TryEnqueue("bytes","C",0,106,Append("unexpected"),out var fullBytes)==FitWriteAdmission.Busy&&
            Await(fullBytes)==FitWriteOutcome.Busy,"byte budget");
        Check(queue.TryEnqueue("slot2","D",0,100,Append("D"),out var d)==FitWriteAdmission.Accepted,"fourth");
        Check(queue.TryEnqueue("count","E",0,1,Append("unexpected"),out var fullCount)==FitWriteAdmission.Busy&&
            Await(fullCount)==FitWriteOutcome.Busy,"count budget");
        Check(queue.TryEnqueue("huge","X",0,401,Append("unexpected"),out var large)==FitWriteAdmission.Busy&&
            Await(large)==FitWriteOutcome.Busy,"oversized work may only run alone");
        var loaded=queue.Snapshot();
        Check(loaded.PendingCount==4&&loaded.PendingBytes==395&&loaded.Rejected==3,"backlog reporting");
        release.Set();
        foreach(var job in new[]{a,b,again,d})Check(Await(job)==FitWriteOutcome.Saved,"admitted work did not converge");
        queue.WhenIdle().WaitAsync(TimeSpan.FromSeconds(5)).GetAwaiter().GetResult();
        var idle=queue.Snapshot();
        Check(order.SequenceEqual(new[]{"A","B","A","D"})&&idle.PendingBytes==0&&idle.Saved==4&&idle.Retries>=1,"durability order, retries or unfinished work");
        Check(idle.PeakBytes==395&&idle.PeakCount==4,"wrong high-water marks");

        using var admitted=new ManualResetEventSlim();
        using var finish=new ManualResetEventSlim();
        Check(queue.TryEnqueue("huge","X",0,401,ct=>{admitted.Set();return finish.Wait(5000,ct);},out large)==FitWriteAdmission.Accepted,
            "single oversized fit was permanently excluded");
        Check(admitted.Wait(5000)&&queue.TryEnqueue("extra","E",0,1,Append("unexpected"),out _)==FitWriteAdmission.Busy,
            "admitted a second fit alongside an oversized item");
        finish.Set();
        Check(Await(large)==FitWriteOutcome.Saved&&queue.Snapshot().OversizeAccepted==1,"oversized fit failed to converge");

        using var started=new ManualResetEventSlim();
        queue.TryEnqueue("old","a",1,100,ct=>{
            started.Set();ct.WaitHandle.WaitOne(TimeSpan.FromSeconds(5));ct.ThrowIfCancellationRequested();
            throw new InvalidOperationException("cancel signal not delivered");
        },out var active);
        Check(started.Wait(5000),"cancel did not reach active writer");
        queue.TryEnqueue("old","b",1,100,Append("escaped"),out var waiting);
        queue.CancelPending();
        queue.TryEnqueue("old","b",2,100,Append("new"),out var replacement);
        Check(Await(active)==FitWriteOutcome.Cancelled&&Await(waiting)==FitWriteOutcome.Cancelled&&
            Await(replacement)==FitWriteOutcome.Saved&&!order.Contains("escaped"),"load/clear cancelled the wrong generation");
        queue.WhenIdle().WaitAsync(TimeSpan.FromSeconds(5)).GetAwaiter().GetResult();
        var stalled=new FitWriteQueue(4,400,busyWindowMs:40);
        using var stillBusy=new ManualResetEventSlim();
        stalled.TryEnqueue("peer","first",0,100,_=>{stillBusy.Set();throw new FitCacheBusyException("persistent lock");},out var first);
        Check(stillBusy.Wait(5000),"sustained busy fixture did not start");
        stalled.TryEnqueue("peer","second",0,100,Append("escaped"),out var second);
        Check(Await(first)==FitWriteOutcome.Locked&&Await(second)==FitWriteOutcome.Locked,"busy backlog silently lost or did not drain");
        stalled.WhenIdle().WaitAsync(TimeSpan.FromSeconds(5)).GetAwaiter().GetResult();
        var afterBusy=stalled.Snapshot();
        Check(afterBusy.Locked==2&&afterBusy.PendingCount==0&&afterBusy.PendingBytes==0,"lock charges not released");
        stalled.CancelPending(); // next generation can probe without waiting for the previous cooldown
        stalled.TryEnqueue("peer","new",1,100,Append("reopened"),out var probe);
        Check(Await(probe)==FitWriteOutcome.Saved,"writer did not reopen after load/clear");
        if(store!=null)Replay(store);
    }

    sealed class Kernel:IFitKernel {
        public string CacheContract=>"pressure-replay-test";
        public FitOutput Solve(FitInput input,CancellationToken token)=>new(true,input.Source.Positions,input.Source.Normals);
    }
    static void Replay(FitStore store){
        const int n=96;
        var kernel=new Kernel();var work=new FitWork(store,kernel);
        var geo=new Geometry(new[]{Vector3.One},new[]{Vector3.UnitZ},Array.Empty<int>(),"fixture");
        var inputs=Enumerable.Range(0,n).Select(i=>new FitInput(kernel.CacheContract,"test",i.ToString(),
            new("test","generic"),geo,geo,ImmutableArray<Geometry>.Empty)).ToArray();
        var results=new Dictionary<string,WorkResult>();
        using var locked=new ManualResetEventSlim();using var release=new ManualResetEventSlim();
        store.Writer.TryEnqueue("hold","first",store.Epoch,32L*1024*1024,
            ct=>{locked.Set();return release.Wait(TimeSpan.FromSeconds(10),ct);},out var hold);
        Check(locked.Wait(5000),"could not reserve writer budget");
        void Pump()=>work.Pump((_,_)=>{},(key,result)=>results[key]=result);
        int offered=0;
        var clock=Stopwatch.StartNew();
        while(results.Count<n&&clock.Elapsed.TotalSeconds<8){
            while(offered<n&&work.Submit(inputs[offered],false)==WorkState.Queued)offered++;
            Pump();Thread.Sleep(1);
        }
        Check(results.Count==n&&work.DeferredWrites==n,"busy writer delayed rendering or forgot retry intents");
        Check(work.DeferredBytes is >0 and <=256*1024,"descriptor high water exceeded");
        release.Set();Check(Await(hold)==FitWriteOutcome.Saved,"write hold");
        clock.Restart();
        while((work.DeferredWrites!=0||results.Values.Any(v=>v.WriteCompletion is {IsCompleted:false}))&&clock.Elapsed.TotalSeconds<8){
            Pump();Thread.Sleep(1);
        }
        Check(work.DeferredWrites==0&&work.DeferredBytes==0,"replay backlog did not drain");
        foreach(var (key,result) in results){
            Check(result.WriteCompletion?.Result==FitWriteOutcome.Saved&&store.ReadCurrent(key,1,null,out _)!=null,
                "visible fit was never persisted after writer recovered");
        }
    }
}
