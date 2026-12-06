using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;
using SharedFigureRuntime.Contracts;

internal static class TemplatePoints {
    record Sample(string Slot,string Key,int Format,string Payload,string? Basis);
    static object Pass(FitCacheDatabaseV2 db,Sample[] rows) {
        var process=Process.GetCurrentProcess();long allocated=GC.GetTotalAllocatedBytes(true);
        TimeSpan cpu=process.TotalProcessorTime;var times=new double[rows.Length];
        long start=Stopwatch.GetTimestamp();
        for(int i=0;i<rows.Length;i++) {
            var row=rows[i];long tick=Stopwatch.GetTimestamp();
            var data=db.ReadCurrentOnWorker(row.Slot,row.Key,row.Format,out var epoch,out var basis,CancellationToken.None);
            times[i]=Stopwatch.GetElapsedTime(tick).TotalMilliseconds;
            if(epoch!=0 || data==null || Convert.ToHexString(SHA256.HashData(data))!=row.Payload ||
                (basis==null?null:Convert.ToHexString(SHA256.HashData(basis)))!=row.Basis)
                throw new InvalidDataException("Exact point read differed");
        }
        var wall=Stopwatch.GetElapsedTime(start).TotalMilliseconds;
        double first=times[0];Array.Sort(times);double Q(double f)=>times[(int)Math.Ceiling(times.Length*f)-1];
        process.Refresh();return new {count=times.Length,first,wall,p50=Q(.5),p95=Q(.95),p99=Q(.99),max=times[^1],
            cpuMs=(process.TotalProcessorTime-cpu).TotalMilliseconds,rss=process.WorkingSet64,peakRss=process.PeakWorkingSet64,
            allocated=GC.GetTotalAllocatedBytes(true)-allocated};
    }
    static void Main(string[] args) {
        var rows=JsonSerializer.Deserialize<Sample[]>(File.ReadAllText(args[1]))!;
        var db=new FitCacheDatabaseV2(args[0]);var first=Pass(db,rows);var warm=Pass(db,rows);
        Console.WriteLine(JsonSerializer.Serialize(new {first,warm}));
    }
}
