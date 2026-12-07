// Compiled only in the public validation host. Readback uses a new process/store/save root.
using System.Collections.Immutable;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime.Contracts;
using SharedFigureRuntime;
using Vec = System.Numerics.Vector3;

namespace RatkinFacePlaybackTest {
    static partial class AutomaticClothingFit59 {
        internal static Func<Task<FitWriteOutcome>> PrepareTailSheet(FitStore store, string key,
                FitReceipt receipt, byte[] wire, Vec[] input, OutfitKey[] history) {
            var data = DecodeSheet(wire,key,input.Length/2) ?? throw new InvalidDataException("Bad source sheet witness");
            UnityEngine.Vector3[] Part(int start) => input.Skip(start).Take(input.Length/2)
                .Select(v=>new UnityEngine.Vector3(v.X,v.Y,v.Z)).ToArray();
            var publication = new SheetPublication(store,key,receipt,Part(0),Part(input.Length/2),data,0);
            return () => publication.Submit(history,true);
        }
    }
}

internal static class WriteTailNative {
    sealed record Witness(string Slot, string Key, int Format, string Shape, string[] Outfit,
        string Target, string Context, int Index, string Signature, string Body, string Source, OutfitKey[] History);
    sealed record Fit(Witness Sample, FitSlot Slot, byte[] Body, byte[] Wire, Func<CancellationToken,Task<FitWriteOutcome>> Submit);
    sealed class Observation {
        public string id {get;init;} = ""; public string key {get;init;} = "";
        public int format {get;init;}
        public long issueTick {get;set;}
        public long returnTick {get;set;}
        public long workerStartTick {get;set;}
        public long commitEnterTick {get;set;}
        public long commitReturnTick {get;set;}
        public long persistReturnTick {get;set;}
        public long completionTick {get;set;}
        public long? firstPixelTick => null;
        public int ownerThread {get;set;}
        public int workerThread {get;set;}
        public int commitThread {get;set;}
        public int completionThread {get;set;}
        public int pendingAfterIssue {get;set;}
        public string outcome {get;set;} = "";
    }
    // The immutable lookup is populated once, before any worker starts. Only the worker publishes commit markers.
    static readonly Dictionary<string,Observation> rows = new(StringComparer.Ordinal);
    [ThreadStatic] static Observation? executing;
    static string? holdId;
    static long barrierReachedTick, barrierReleasedTick;
    static readonly ManualResetEventSlim atCommit = new(false), permit = new(false);
    static bool dropCommitMarker;
    static long Now() => Stopwatch.GetTimestamp();
    static int ThreadId => Environment.CurrentManagedThreadId;

    public static void Worker(string address) {
        executing = rows[address];
        if (executing.workerStartTick == 0) executing.workerStartTick = Now();
        executing.workerThread = ThreadId;
    }
    public static void Persisted() {
        if (executing != null) executing.persistReturnTick = Now();
        executing = null;
    }
    public static void BeforeCommit() {
        if (executing == null) throw new InvalidDataException("Unattributed data COMMIT");
        if (executing.id == holdId) {
            barrierReachedTick=Now();
            atCommit.Set();
            if (!permit.Wait(TimeSpan.FromSeconds(8))) throw new TimeoutException("Owner waited for held COMMIT");
        }
        executing.commitThread = ThreadId;
        executing.commitEnterTick = Now();
    }
    public static void AfterCommit() {
        if (!dropCommitMarker) executing!.commitReturnTick = Now();
    }
    public static void Completing(string address,FitWriteOutcome outcome) {
        var row = rows[address];
        row.completionThread = ThreadId;
        row.outcome = outcome.ToString();
        row.completionTick = Now();
        executing = null;
    }
    static void Check(bool ok,string message) {
        if (!ok) throw new InvalidDataException(message);
    }
    static byte[] SheetWire(string key,byte[] body) {
        using var mem = new MemoryStream();
        using (var w = new BinaryWriter(mem,Encoding.UTF8,true)) {
            w.Write(1); w.Write(key); w.Write(body,1,body.Length-1);
        }
        var data=mem.ToArray();
        return SHA256.HashData(data).Concat(data).ToArray();
    }
    static Fit Prepare(Witness w,string directory,FitStore store) {
        var slot = new FitSlot(OutfitKey.Of(w.Shape,w.Outfit),w.Target,w.Context,w.Index);
        Check(slot.Id==w.Slot,"Wrong slot address");
        var receipt = new FitReceipt(slot,w.Signature);
        var body=File.ReadAllBytes(Path.Combine(directory,w.Body));
        var source=MemoryMarshal.Cast<byte,Vec>(File.ReadAllBytes(Path.Combine(directory,w.Source))).ToArray();
        var wire=w.Format==15 ? SheetWire(w.Key,body) : Array.Empty<byte>();
        if (w.Format==15) {
            var submit=AutomaticClothingFit59.PrepareTailSheet(store,w.Key,receipt,wire,source,w.History);
            return new(w,slot,body,wire,_=>submit());
        }
        Check(w.Format==5,"Unknown witness format");
        var vectors=MemoryMarshal.Cast<byte,Vec>(body).ToArray();
        int n=vectors.Length/2;
        var output=new FitOutput(true,vectors[..n].ToImmutableArray(),vectors[n..].ToImmutableArray());
        var geometry=new Geometry(source[..n],source[n..],Array.Empty<int>(),"public-low-fixture");
        var retained=512L+body.Length+source.Length*12L;
        var address=FitStore.WriteAddress(slot,w.Key);
        return new(w,slot,body,wire,token=>store.QueuePanel(address,w.Key,0,receipt,geometry,n,()=>output,
            token,output,w.History,retained));
    }
    static void Verify(FitStore store,Fit f,string key,bool hit) {
        var w=f.Sample;
        if (w.Format==15) {
            var bytes=store.ReadSheet(key,0,f.Slot);
            Check(hit ? bytes!=null && bytes.AsSpan().SequenceEqual(f.Wire) : bytes==null,"Sheet readback or wrong-key failure");
        } else {
            var fit=store.Read(key,f.Body.Length/24,0,f.Slot);
            Check(hit ? fit!=null && MemoryMarshal.AsBytes(fit.Positions.AsSpan()).SequenceEqual(f.Body.AsSpan(0,f.Body.Length/2))
                && MemoryMarshal.AsBytes(fit.Normals.AsSpan()).SequenceEqual(f.Body.AsSpan(f.Body.Length/2))
                : fit==null, "Panel readback or wrong-key failure");
        }
    }
    static Task<FitWriteOutcome> Submit(FitStore store,Fit f,CancellationToken token=default) {
        var row=rows["s"+f.Sample.Slot];
        row.ownerThread=ThreadId;
        row.issueTick=Now();
        var task=f.Submit(token);
        row.returnTick=Now();
        row.pendingAfterIssue=store.Writer.Snapshot().PendingCount;
        return task;
    }
    static object Info(string install,bool windows) {
        using var p=Process.GetCurrentProcess();
        var m=p.Modules.Cast<ProcessModule>().First(v=>windows ? v.ModuleName.Equals("winsqlite3.dll",StringComparison.OrdinalIgnoreCase)
            : v.ModuleName.StartsWith("libsqlite3.so",StringComparison.Ordinal));
        Check(!windows || string.Equals(Path.GetDirectoryName(m.FileName),Environment.SystemDirectory,
            StringComparison.OrdinalIgnoreCase),"Expected Windows system winsqlite3.dll");
        using var db=new FitSqlite(Path.Combine(install,"ClothingFitCache59","fits.sqlite3"),false);
        return new {library=m.FileName,schema=db.Scalar("pragma user_version"),pageSize=db.Scalar("pragma page_size"),rows=db.Scalar("select count(*) from fits"),
            uniqueKeys=db.Scalar("select count(distinct k) from fits"),distinctHistoryPackets=db.Scalar("select count(distinct h) from fits")};
    }
    static int Main(string[] args) {
        try { Run(args); return 0; }
        catch (Exception error) {
            // Negative controls use a normal nonzero exit; avoid an OS crash reporter or dump.
            Console.Error.WriteLine(error);
            return 2;
        }
    }
    static void Run(string[] a) {
        string mode=a[0],install=a[1],directory=a[2],runId=a[4];
        bool windows=a[3]=="windows";
        Check((windows && OperatingSystem.IsWindows() || a[3]=="linux" && OperatingSystem.IsLinux()) &&
            RuntimeInformation.ProcessArchitecture==Architecture.X64,"Unexpected native host");
        var store=new FitStore(install,Path.Combine(install,mode+"-save"));
        var witnesses=JsonSerializer.Deserialize<Witness[]>(File.ReadAllText(Path.Combine(directory,"cases.json")))!;
        var fits=witnesses.Select(w=>Prepare(w,directory,store)).ToArray();
        if (a[5]=="reverse") Array.Reverse(fits);
        foreach (var f in fits) rows.Add("s"+f.Sample.Slot,new(){id=f.Sample.Slot,key=f.Sample.Key,format=f.Sample.Format});
        Check(fits.Length==64 && fits.Select(v=>v.Sample.Key).Distinct().Count()==fits.Length,"Need 64 independent keys");
        if (mode=="reopen" || mode=="bad-history" || mode=="reopen-held") {
            var valid=mode=="reopen-held" ? fits.Where(v=>v.Sample.Format==5).Take(1).ToArray() : fits;
            var receipts=store.ReadReceipts().ToDictionary(r=>r.Slot.Id);
            Check(receipts.Count==valid.Length+int.Parse(a[6]),"Unexpected reopened history count");
            foreach (var f in valid) {
                Verify(store,f,f.Sample.Key,true);
                Verify(store,f,(f.Sample.Key[0]=='A'?"B":"A")+f.Sample.Key[1..],false);
                var r=receipts[f.Sample.Slot];
                var expect=f.Sample.History;
                if (mode=="bad-history" && ReferenceEquals(f,valid[0])) {
                    Check(expect.Length >= 2 && expect[0] != expect[1],"Expected two distinct history items");
                    expect=(OutfitKey[])expect.Clone();
                    (expect[0],expect[1])=(expect[1],expect[0]);
                }
                Check(r.Slot==f.Slot && r.Signature==f.Sample.Signature && r.SupportedFormat &&
                    r.Recent.SequenceEqual(expect),"Ordered history differs from witness");
            }
            if (mode=="reopen-held") {
                var cancelled=fits.Where(v=>v.Sample.Format==5).Skip(1).First();
                Verify(store,cancelled,cancelled.Sample.Key,false);
            }
            Check(store.Commits==0,"Readback wrote cache");
            Console.WriteLine(JsonSerializer.Serialize(new {runId,mode,processId=Environment.ProcessId,
                exact=valid.Length,wrongKeys=valid.Length,ordered=receipts.Count,commits=store.Commits,db=Info(install,windows)}));
            return;
        }
        using var process=Process.GetCurrentProcess();
        var cpu=process.TotalProcessorTime;
        int count=0;
        long start=Now(), allocated=GC.GetTotalAllocatedBytes(true);
        dropCommitMarker=mode=="drop-marker";
        if (mode=="held") {
            var pair=fits.Where(v=>v.Sample.Format==5).Take(2).ToArray();
            holdId=pair[0].Sample.Slot;
            var first=Submit(store,pair[0]);
            Check(atCommit.Wait(TimeSpan.FromSeconds(8)),"Worker never reached held COMMIT");
            using var cts=new CancellationTokenSource();
            var cancel=Submit(store,pair[1],cts.Token);
            var joined=pair[0].Submit(default);
            Check(ReferenceEquals(first,joined) && !first.IsCompleted && !cancel.IsCompleted,"Queue failed concurrent join");
            cts.Cancel();
            // Separate coordinator pause, outside all foreground offer clocks.
            Thread.Sleep(45);
            barrierReleasedTick=Now(); permit.Set();
            Check(first.GetAwaiter().GetResult()==FitWriteOutcome.Saved && joined.Result==FitWriteOutcome.Saved &&
                cancel.Result==FitWriteOutcome.Cancelled,"Held/duplicate/cancel outcome differs");
            Check(rows["s"+holdId].returnTick < barrierReleasedTick &&
                rows["s"+holdId].commitEnterTick >= barrierReleasedTick &&
                store.Writer.Snapshot().Joined==1,"Held COMMIT overlapped owner admission");
            count=1;
        } else {
            Check(mode is "write" or "repeat" or "drop-marker","Unknown write mode");
            foreach (var batch in fits.Chunk(8)) {
                // The fixture starts the next burst after the previous one drains. No measured offer waits for persistence.
                var pending=batch.Select(f=>Submit(store,f)).ToArray();
                Check(Task.WhenAll(pending).Wait(TimeSpan.FromSeconds(30)) &&
                    pending.All(t=>t.Result==FitWriteOutcome.Saved),"Lost or declined eligible job");
            }
            count=mode=="repeat" ? 0 : fits.Length;
        }
        store.Writer.WhenIdle().Wait();
        long end=Now();
        var accepted=rows.Values.Where(r=>r.issueTick!=0).OrderBy(r=>r.issueTick).ToArray();
        foreach (var r in accepted) {
            Check(r.issueTick<=r.returnTick && r.ownerThread!=r.completionThread &&
                r.completionTick>=r.issueTick,"Missing/foreground completion");
            if (r.outcome=="Cancelled") { Check(r.commitEnterTick==0 && r.commitReturnTick==0,"Cancelled job committed"); continue; }
            Check(r.workerThread!=r.ownerThread && r.workerStartTick>=r.issueTick && r.persistReturnTick>=r.workerStartTick &&
                r.completionTick>=r.persistReturnTick,"Worker execution crossed timing boundaries");
            if (mode=="repeat") Check(r.commitEnterTick==0 && r.commitReturnTick==0,"Duplicate opened data COMMIT");
            else Check(r.workerStartTick<=r.commitEnterTick && r.commitEnterTick<=r.commitReturnTick &&
                r.commitReturnTick<=r.persistReturnTick && r.commitThread==r.workerThread,"Missing or invalid successful COMMIT markers");
        }
        var queue=store.Writer.Snapshot();
        Check(store.Commits==count && queue.PendingCount==0 && queue.PendingBytes==0 && queue.Failed==0,"Queue failed to converge");
        process.Refresh();
        Console.WriteLine(JsonSerializer.Serialize(new {mode,runId,processId=Environment.ProcessId,
            stopwatchFrequency=Stopwatch.Frequency,clock=windows?"Windows QPC":"Linux Stopwatch",beginTick=start,endTick=end,
            cpuMs=(process.TotalProcessorTime-cpu).TotalMilliseconds,peakRss=process.PeakWorkingSet64,allocatedBytes=GC.GetTotalAllocatedBytes(true)-allocated,
            barrierReachedTick,barrierReleasedTick,commits=store.Commits,writeOpens=store.WriteOpens,queue,samples=accepted,db=Info(install,windows),firstPixelTick=(long?)null}));
    }
}
