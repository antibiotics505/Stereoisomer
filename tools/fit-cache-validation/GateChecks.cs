using SharedFigureRuntime.Contracts;

internal static class GateChecks {
    internal static void Run() {
        var root = Directory.CreateTempSubdirectory("fit-admission-test-");
        try {
            CancelWarmReader(Path.Combine(root.FullName,"warm-reader"));
            LegacyMove(root.FullName);
            CancelBeforeAdmission(Path.Combine(root.FullName,"database"));
        } finally { root.Delete(true); }
    }

    delegate byte[]? WorkerRead(FitCacheDatabaseV2 database,string? slot,string key,int format,
        out long epoch,out byte[]? basis,CancellationToken token);

    static void CancelWarmReader(string directory) {
        // Historical cores still run the publication controls below.
        var method = typeof(FitCacheDatabaseV2).GetMethod("ReadCurrentOnWorker");
        if (method == null) return;
        var read = method.CreateDelegate<WorkerRead>();
        var database = new FitCacheDatabaseV2(directory);
        string key = new('A',64);
        database.Write(null,key,5,0,[7],null,null,default);
        if (read(database,null,key,5,out _,out _,default) is not [7])
            throw new Exception("Failed to prime the idle reader");
        try {
            read(database,null,key,5,out _,out _,new CancellationToken(true));
            throw new Exception("Cancelled worker returned an idle-reader hit");
        } catch (OperationCanceledException) { }
        // The owned timer closes the retained handle before Windows can remove the fixture.
        if (OperatingSystem.IsWindows() && !SpinWait.SpinUntil(
            () => !File.Exists(Path.Combine(directory,"fits.sqlite3-shm")),TimeSpan.FromSeconds(10)))
            throw new Exception("Idle reader did not release its WAL index");
    }

    static void LegacyMove(string directory) {
        using var atMove = new ManualResetEventSlim();
        using var release = new ManualResetEventSlim();
        var legacy = Task.Run(() => FitCacheStorageV1.Atomic(directory,Path.Combine(directory,"v1.fit"),
            stream => stream.WriteByte(1),default,null,null,null,null,() => { atMove.Set(); release.Wait(); }));
        try {
            if (!atMove.Wait(TimeSpan.FromSeconds(5))) throw new Exception("Legacy writer failed to reach file move");
            var loader = Task.Run(() => { using var transition = FitCacheDatabaseV2.EnterLoadTransition(); });
            if (!loader.Wait(TimeSpan.FromSeconds(2))) throw new Exception("V1 file move blocked the V2 load gate");
        } finally { release.Set(); legacy.GetAwaiter().GetResult(); }
    }

    static void CancelBeforeAdmission(string directory) {
        var db = new FitCacheDatabaseV2(directory);
        var id = new string('C',64);
        using var ready = new ManualResetEventSlim();
        using var cancellation = new CancellationTokenSource();
        Task worker;
        bool reached;
        using (FitCacheDatabaseV2.EnterLoadTransition()) {
            worker = Task.Run(() => {
                try {
                    db.Write(id,id,5,0,new byte[]{1},new byte[]{2},null,cancellation.Token,
                        mergeRecent: _ => { ready.Set(); return null; });
                    throw new Exception("Cancelled write was admitted");
                } catch (OperationCanceledException) when (cancellation.IsCancellationRequested) { }
            });
            reached = ready.Wait(TimeSpan.FromSeconds(5));
            cancellation.Cancel();
        }
        worker.GetAwaiter().GetResult();
        if (!reached) throw new Exception("Missing prepared transaction");
        if (db.Receipts(0,null,1).Count != 0) throw new Exception("Cancelled receipt became visible");
    }
}
