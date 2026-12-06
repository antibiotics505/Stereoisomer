// Functional fault injection. A retryable database failure is injected at the probe boundary.
using System.Collections.Immutable;
using System.Diagnostics;
using System.Text.Json;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime.Contracts;
using V = System.Numerics.Vector3;

internal static partial class FramePerf {
    static int liveBusy, duplicateBusy, liveErrors, duplicateErrors;
    static string? watchedKey;
    static CancellationTokenSource? cancelDuplicating;
    internal static void BusyAtProbe(string key, long? requested, bool worker) {
        if (key != watchedKey) return;
        if (!requested.HasValue && worker && Interlocked.Decrement(ref liveBusy) >= 0) {
            Interlocked.Increment(ref liveErrors);
            throw new FitCacheBusyException("Injected WAL read pressure");
        }
        if (requested.HasValue && Interlocked.Decrement(ref duplicateBusy) >= 0) {
            Interlocked.Increment(ref duplicateErrors);
            cancelDuplicating?.Cancel();
            throw new FitCacheBusyException("Injected duplicate-probe contention");
        }
    }
    static FitStore Reopened() => new(PlaybackMod.Pack.RootDir,
        Path.Combine(Path.GetDirectoryName(PlaybackMod.Pack.RootDir)!, "other-save"));

    static int ForcedSheetUpdate(FitStore store, string scenario) {
        var receipt=Receipt(7);
        string key=Hash("existing sheet");
        byte[] wire={3,17,91,42};
        store.Remember(OutfitKey.Of("fixture",new[]{"old"}));
        if(!store.WriteSheet(key,store.Epoch,_=>false,()=>wire,receipt))throw new IOException("Seed sheet failed");
        var existing=store.ReadSheet(key,store.Epoch,receipt.Slot)!;
        var oldHistory=store.ReadReceipts().Single().Recent;
        store.Remember(OutfitKey.Of("fixture",new[]{"new"}));
        var nextHistory=store.ReceiptHistory();
        int calls=0,encodes=0;
        bool suppliedExact=true;
        long attempts=store.PublishAttempts;
        watchedKey=key;duplicateBusy=1;
        bool result=store.WriteSheet(key,store.Epoch,blob=>{
            calls++;
            suppliedExact &= existing.AsSpan().SequenceEqual(blob);
            return false;
        },()=>{encodes++;return wire;},receipt);
        watchedKey=null;
        var fresh=Reopened();
        var copy=fresh.ReadSheet(key,fresh.Epoch,receipt.Slot);
        var history=fresh.ReadReceipts().Single().Recent;
        Console.WriteLine(JsonSerializer.Serialize(new{scenario,result,calls,encodes,suppliedExact,
            snapshotChanged=!history.SequenceEqual(oldHistory),submittedHistory=history.SequenceEqual(nextHistory),
            geometryExact=copy!=null&&copy.AsSpan().SequenceEqual(existing),publicationDelta=store.PublishAttempts-attempts}));
        return 0;
    }

    static int BusyHistory(FitStore store, string scenario) {
        if(scenario=="force-sheet-update")return ForcedSheetUpdate(store,scenario);
        string prior=Hash("known"), requested=scenario is "changed" or "sync-changed"?Hash("new-key"):prior;
        FitReceipt receipt=Receipt(7);
        var original=new FitOutput(true,ImmutableArray.Create(V.Zero),ImmutableArray.Create(V.UnitY));
        var replacement=scenario is "changed" or "sync-changed"?new FitOutput(true,ImmutableArray.Create(V.UnitX),ImmutableArray.Create(V.UnitY)):original;
        var oldMenu=OutfitKey.Of("fixture",new[]{"prior"});
        var newMenu=OutfitKey.Of("fixture",new[]{"subsequent"});
        store.Remember(oldMenu);
        long epoch=store.Epoch;
        if(!store.Write(prior,original,1,epoch,default,receipt))throw new IOException("Seed publication failed");
        var oldHistory=store.ReadReceipts().Single().Recent.ToArray();
        _=store.ReadCurrent(prior,1,receipt.Slot,out var current,CancellationToken.None);
        if(current!=epoch)throw new Exception("Cannot establish source epoch");
        store.Remember(newMenu);
        var newHistory=store.ReceiptHistory();
        if(oldHistory.SequenceEqual(newHistory))throw new Exception("History is not a discriminating witness");
        using var token=new CancellationTokenSource();
        watchedKey=requested;
        bool noFault=scenario=="no-fault";
        liveBusy=noFault?0:4; duplicateBusy=scenario is "persistent" or "sync-persistent"?int.MaxValue:noFault?0:1;
        cancelDuplicating=scenario is "cancel" or "sync-cancel"?token:null;
        bool found=false,blocked=false;
        try{found=store.ReadCurrent(requested,1,receipt.Slot,out _,CancellationToken.None)!=null;}
        catch(FitCacheBusyException e){blocked=e.ObservedEpoch==epoch;}
        if(!noFault&&!blocked)throw new Exception("Real worker retry path never returned its guarded epoch");
        long attempts=store.PublishAttempts,failures=store.Failures;
        string outcome;
        var duration=Stopwatch.StartNew();
        if(scenario=="synchronous" || scenario.StartsWith("sync-")){
            try{outcome=store.Write(requested,replacement,1,epoch,token.Token,receipt).ToString();}
            catch(OperationCanceledException) when(token.IsCancellationRequested){outcome="Cancelled";}
        }else{
            var task=store.QueuePanel(FitStore.WriteAddress(receipt.Slot,requested),requested,epoch,receipt,null,
                1,()=>replacement,token.Token,replacement,newHistory,24);
            if(!task.Wait(TimeSpan.FromSeconds(18)))throw new TimeoutException("Queue failed to settle");
            outcome=task.Result.ToString();
        }
        duration.Stop();int observedDuplicateFaults=duplicateErrors;
        long publicationDelta=store.PublishAttempts-attempts;
        var queue=store.Writer.Snapshot();
        watchedKey=null;cancelDuplicating=null;
        var fresh=Reopened();
        var durable=fresh.ReadReceipts().Single();
        var value=fresh.Read(requested,1,epoch,receipt.Slot);
        bool stale=prior!=requested&&fresh.Read(prior,1,epoch,receipt.Slot)!=null;
        bool recovered=false;
        string? firstRetry=null;
        if(scenario is "cancel" or "persistent"){
            Task<FitWriteOutcome> Retry() => store.QueuePanel(FitStore.WriteAddress(receipt.Slot,requested),requested,
                epoch,receipt,null,1,()=>replacement,default,replacement,newHistory,24);
            var next=Retry();
            if(!next.Wait(TimeSpan.FromSeconds(6)))throw new TimeoutException("Follow-up publication did not finish");
            firstRetry=next.Result.ToString();
            if(next.Result==FitWriteOutcome.Locked){
                // The production writer exposes Locked during its one-second cooldown.
                Thread.Sleep(1100);
                next=Retry();
            }
            recovered=next.Wait(TimeSpan.FromSeconds(6))&&next.Result==FitWriteOutcome.Saved;
        }
        Console.WriteLine(JsonSerializer.Serialize(new{scenario,epoch,found,blocked,liveErrors,
            observedDuplicateFaults,outcome,elapsedMs=duration.Elapsed.TotalMilliseconds,publicationDelta,failures=store.Failures-failures,
            oldHistory,newHistory,storedHistory=durable.Recent,oldPreserved=durable.Recent.SequenceEqual(oldHistory),
            newStored=durable.Recent.SequenceEqual(newHistory),geometryExact=value!=null&&value.Positions.SequenceEqual(replacement.Positions)
                &&value.Normals.SequenceEqual(replacement.Normals),oldKeyHit=stale,queue,firstRetry,recovered}));
        return 0;
    }
}
