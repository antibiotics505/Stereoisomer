using SharedFigureRuntime.Contracts;

internal static class GateChecks {
    internal static void Run() {
        var root = Directory.CreateTempSubdirectory("fit-admission-test-");
        try {
            CancelWarmReader(Path.Combine(root.FullName,"warm-reader"));
            ReceiptSnapshots(Path.Combine(root.FullName,"receipt-plan"));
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
        WaitForIdle(directory);
    }

    static void ReceiptSnapshots(string directory) {
        var reader = new FitCacheDatabaseV2(directory);
        var writer = new FitCacheDatabaseV2(directory);
        string key = new('E',64), slot = new('B',64);
        // One packed auth row has 143 fixed bytes with history and no basis.
        // Exercise both SHA paths, zero-length opaque metadata and old epoch rejection.
        foreach (int length in new[] {0,368,369,370,4096}) {
            byte[] receipt = Enumerable.Range(0,length).Select(i => (byte)i).ToArray();
            byte[] history = [(byte)(length % 251)];
            writer.WriteWithHistory(slot,key,713,0,[7],receipt,null,history,default);
            var row = reader.ReceiptsWithHistory(0,null,1).Single();
            if (row.Id != slot || !receipt.SequenceEqual(row.Receipt) || !history.SequenceEqual(row.History!))
                throw new Exception("Borrowed receipt plan returned stale bytes");
            // An independent SHA encoder also covers 511/512/513 bytes of total input.
            byte[] header = new byte[14];
            System.Buffers.Binary.BinaryPrimitives.WriteInt32LittleEndian(header,713);
            header[13] = 3;
            byte[] input = [..header,1,..Convert.FromHexString(slot),..Convert.FromHexString(key),
                ..System.Security.Cryptography.SHA256.HashData(new byte[]{7}),
                ..System.Security.Cryptography.SHA256.HashData(history),..receipt];
            using var sql = new SharedFigureRuntime.FitSqlite(Path.Combine(directory,"fits.sqlite3"),false);
            using var select = sql.Prepare("SELECT stamp FROM fits");
            if (!select.Next() || !System.Security.Cryptography.SHA256.HashData(input).SequenceEqual(select.Blob(0)!))
                throw new Exception("Physical row stamp differs from independent SHA-256");
        }
        writer.Clear(default);
        writer.WriteWithHistory(slot,key,713,1,[8],[2],null,[9],default);
        if (reader.Receipts(0,null,128).Count != 0 || reader.ReceiptsWithHistory(1,null,128).Single().History is not [9])
            throw new Exception("Borrowed reader crossed the clear generation");
        WaitForIdle(directory);
    }

    static void WaitForIdle(string directory) {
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
        WaitForIdle(directory);
    }
}
