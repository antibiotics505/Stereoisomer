using RatkinFacePlaybackTest;
using System.Threading;

internal static class AllocationWitness {
    internal static readonly bool Enabled=Environment.GetEnvironmentVariable("FIT_ALLOCATION_WITNESS")=="1";
    static readonly string[] names=["meshFingerprint","geometryInstall","buildEnvelope","readWorker","solveWorker","ownerFit"];
    static readonly long[] ownerBytes=new long[names.Length],ownerCalls=new long[names.Length],
        workerBytes=new long[names.Length],workerCalls=new long[names.Length];
    static readonly List<(WeakReference result,WeakReference part,WeakReference envelope)> installed=new();
    static int owner;
    internal static void Start(){owner=Environment.CurrentManagedThreadId;}
    internal readonly struct Scope(int site):IDisposable {
        readonly long start=Enabled?GC.GetAllocatedBytesForCurrentThread():0;
        public void Dispose(){
            if(!Enabled)return;
            bool main=Environment.CurrentManagedThreadId==owner;
            Interlocked.Add(ref (main?ownerBytes:workerBytes)[site],GC.GetAllocatedBytesForCurrentThread()-start);
            Interlocked.Increment(ref (main?ownerCalls:workerCalls)[site]);
        }
    }
    internal static void Track(AutomaticClothingFit59.Result value){
        if(Enabled)installed.Add((new(value),new(value.Part),new(value.Envelope)));
    }
    static object Snapshot(){
        GC.Collect();GC.WaitForPendingFinalizers();GC.Collect();
        return new{results=installed.Count(x=>x.result.IsAlive),parts=installed.Count(x=>x.part.IsAlive),
            envelopes=installed.Count(x=>x.envelope.IsAlive),managedBytes=GC.GetTotalMemory(false)};
    }
    internal static object? Report(){
        if(!Enabled)return null;
        var before=Snapshot();
        // Only after measuring, draining and verifying the digest. Remove exactly one
        // strong owner; keep the fixture, source assets, immutable surface caches and arrays.
        AutomaticClothingFit59.DropOwnerFits();
        var after=Snapshot();
        return new{names,ownerBytes,ownerCalls,workerBytes,workerCalls,tracked=installed.Count,before,after};
    }
}
