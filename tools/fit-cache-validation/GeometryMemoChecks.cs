using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using SharedFigureRuntime.Contracts;

internal static class GeometryMemoChecks {
    static string Id(string text) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text)));
    static void Check(bool ok,string message) { if (!ok) throw new Exception(message); }

    static byte[] Read(FitCacheDatabaseV2 db,string slot,byte[] expected) {
        var packet = db.Read(Id(slot),Id(slot),5,0,out var basis);
        Check(packet != null && FitPayloadCodecV2.Unpack(packet,basis).SequenceEqual(expected),"Wrong fit bytes: "+slot);
        return packet!;
    }

    static void Write(FitCacheDatabaseV2 db,string slot,byte[] body,byte[] source) {
        db.WriteGeometryWithHistory(Id(slot),Id(slot),5,0,body,source,null,null,default,null,out _);
    }

    static object Functional(string root,byte[] body,byte[] source) {
        var a = new FitCacheDatabaseV2(Path.Combine(root,"old"));
        var b = new FitCacheDatabaseV2(Path.Combine(root,"compact"));
        var first = a.GeometryForWrite(body,source);
        var same = a.GeometryForWrite(body.ToArray(),source.ToArray());
        Check(ReferenceEquals(first,same),"Equal fresh arrays did not share the geometry plan");
        var original = FitPayloadCodecV2.Pack(body,source);
        var compact = FitPayloadCodecV2.PackGeometry(body,source);
        Check(!original.Data.SequenceEqual(compact.Data),"Fixture does not distinguish alternative encodings");
        a.Write(null,Id("old-object"),5,0,original.Data,null,null,default,basis:original.Basis);
        b.Write(null,Id("compact-object"),5,0,compact.Data,null,null,default,basis:compact.Basis);
        Write(a,"frozen",body,source);
        Write(b,"frozen",body,source);
        Check(Read(a,"frozen",body).SequenceEqual(original.Data),"Missed an existing original packet");
        Check(Read(b,"frozen",body).SequenceEqual(compact.Data),"Borrowed a different store's membership");

        var keep = body.ToArray();
        body[^4] ^= 0x41;
        var changed = a.GeometryForWrite(body,source);
        Check(!ReferenceEquals(first,changed) && ReferenceEquals(first.Source!.Value.Original,changed.Source!.Value.Original),
            "A different fit failed to reuse just its shared source");
        Write(a,"changed",body,source);
        Read(a,"changed",body);
        source[source.Length/2] ^= 0x40;
        var changedSource = a.GeometryForWrite(body,source);
        Check(!ReferenceEquals(changedSource.Source!.Value.Original,changed.Source!.Value.Original),"Mutable source reused old bytes");
        Write(a,"changed-basis",body,source);
        Read(a,"changed-basis",body); Read(a,"frozen",keep);

        // Keep the plan strongly reachable in this fixture while workers concurrently select packets and publish.
        var current = a.GeometryForWrite(body,source);
        var peers = new[]{a,b};
        using var start = new ManualResetEventSlim();
        var jobs = Enumerable.Range(0,8).Select(n => Task.Run(() => {
            var db = peers[n%2];
            start.Wait();
            for (int i = 0; i < 6; i++) {
                string slot = "parallel-"+n+"-"+i;
                for (int retry = 0;;retry++) {
                    try { Write(db,slot,body,source); break; }
                    catch (FitCacheBusyException) when (retry < 8) { Thread.Yield(); }
                }
                Read(db,slot,body);
            }
        })).ToArray();
        start.Set(); Task.WaitAll(jobs);
        GC.KeepAlive(first); GC.KeepAlive(changed); GC.KeepAlive(current);
        return new{independentCatalogues=2,concurrentWriters=jobs.Length,concurrentRows=48,
            equalDistinctArrays=true,mutatedSource=true,mutatedResult=true,originalSnapshot=true};
    }

    static object Bench(string root,byte[] body,byte[] source,string mode,int count) {
        var db = new FitCacheDatabaseV2(root);
        var samples = new List<double>();
        long allocated=GC.GetAllocatedBytesForCurrentThread();
        for (int i=0;i<count;i++) {
            var input=body.ToArray();
            if (mode=="basis") input[^4]=(byte)(input[^4]+i);
            var raw=source.ToArray();
            long start=Stopwatch.GetTimestamp();
            Write(db,"bench"+i,input,raw);
            samples.Add(Stopwatch.GetElapsedTime(start).TotalMilliseconds);
        }
        long bytes=GC.GetAllocatedBytesForCurrentThread()-allocated;
        for (int i=0;i<count;i++) {
            var expected=body.ToArray();
            if (mode=="basis") expected[^4]=(byte)(expected[^4]+i);
            Read(db,"bench"+i,expected);
        }
        var sorted=samples.Order().ToArray();
        double P(double f)=>sorted[(int)Math.Ceiling(f*count)-1];
        return new{count,mode,verified=count,allocated=bytes,p50=P(.5),p95=P(.95),p99=P(.99),max=sorted[^1]};
    }

    static void Main(string[] args) {
        var body=File.ReadAllBytes(args[1]); var source=File.ReadAllBytes(args[2]);
        object result=args[0]=="check" ? Functional(args[3],body,source) :
            Bench(args[3],body,source,args[0],int.Parse(args[4]));
        Console.WriteLine(JsonSerializer.Serialize(result));
    }
}
