// Standalone worker diagnostic. Both variants run the same verified V2 lookup and decoder.
using System.Diagnostics;
using System.Text.Json;
using SharedFigureRuntime.Contracts;

internal static class ReaderSpareChecks {
    internal static int Opens, Closes;
    readonly record struct Row(string Slot, string Key, int Format, byte[] Expected);
    static int Main(string[] args) {
        using var manifest=JsonDocument.Parse(File.ReadAllBytes(args[1]));
        string root=Path.GetDirectoryName(args[1])!;
        var samples=manifest.RootElement.GetProperty("rows").EnumerateArray().ToArray();
        var rows=Enumerable.Range(0,192).Select(i=>{
            var x=samples[i*samples.Length/192];
            return new Row(x.GetProperty("slotId").GetString()!,x.GetProperty("key").GetString()!,
                x.GetProperty("format").GetInt32(),File.ReadAllBytes(Path.Combine(root,x.GetProperty("body").GetString()!)));
        }).ToArray();
        var db=new FitCacheDatabaseV2(args[0]);
        int lanes=int.Parse(args[2]);
        var ms=new double[rows.Length];var decoded=new double[ms.Length];
        var released=new ManualResetEventSlim();var ready=new CountdownEvent(lanes);
        var workers=Enumerable.Range(0,lanes).Select(lane=>Task.Factory.StartNew(()=>{
            ready.Signal();released.Wait();
            for(int i=lane;i<rows.Length;i+=lanes){
                var row=rows[i];long tick=Stopwatch.GetTimestamp();
                var bytes=db.ReadCurrentOnWorker(row.Slot,row.Key,row.Format,out long epoch,out var basis,CancellationToken.None);
                ms[i]=Stopwatch.GetElapsedTime(tick).TotalMilliseconds;
                if(epoch!=0||bytes==null||!FitPayloadCodecV2.Unpack(bytes,basis).AsSpan().SequenceEqual(row.Expected))
                    throw new InvalidDataException("Worker read differs from public solver output "+i);
                decoded[i]=Stopwatch.GetElapsedTime(tick).TotalMilliseconds;
            }
        },CancellationToken.None,TaskCreationOptions.LongRunning,TaskScheduler.Default)).ToArray();
        ready.Wait();released.Set();Task.WaitAll(workers);
        int opens=Opens,closes=Closes;
        using var proc=Process.GetCurrentProcess();proc.Refresh();
        long peakRss=proc.PeakWorkingSet64;
        if(!SpinWait.SpinUntil(()=>Volatile.Read(ref Closes)==opens,TimeSpan.FromSeconds(5)))
            throw new InvalidOperationException("Idle read handles were not retired.");
        Console.WriteLine(JsonSerializer.Serialize(new {lanes,reads=rows.Length,distinctBodies=rows.Select(x=>Convert.ToHexString(
            System.Security.Cryptography.SHA256.HashData(x.Expected))).Distinct().Count(),ms,decoded,opens,closes,
            idleAtEnd=opens-closes,closesAfterIdle=Closes,peakRss}));
        return 0;
    }
}
