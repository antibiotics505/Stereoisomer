#nullable enable
using System.Buffers.Binary;
using System.Security.Cryptography;

namespace SharedFigureRuntime.Contracts;

/// <summary>The platform store is temporarily locked by a peer or by recovery.</summary>
public sealed class FitCacheBusyException : IOException {
    public FitCacheBusyException(string message) : base(message) { }
    /// <summary>A prior generation for a conditional write after a BUSY probe. It
    /// cannot authorize a hit, including reuse of pending work.</summary>
    public long? ObservedEpoch { get; internal set; }
}

/// <summary>A provider-owned, save-independent fit store. Pass a private directory in the mod installation.
/// Keys and slot identifiers are SHA-256 hex. Payload, optional shared basis and receipt formats belong to the caller.</summary>
public sealed class FitCacheDatabaseV2 {
    const int ApplicationId = 0x53464954; // SFIT
    readonly string directory, path;
    readonly object readerGate = new();
    readonly SemaphoreSlim workerOpen = new(1,1);
    FitSqlite? idleReader;
    Timer? idleTimer;
    long idleUntil;
    long observedEpoch = -1;
    WeakReference<FitPayloadCodecV2.GeometryPackets>? lastGeometry;

    public FitCacheDatabaseV2(string directory) {
        this.directory = Path.GetFullPath(directory);
        path = Path.Combine(this.directory, "fits.sqlite3");
    }

    /// <summary>Hold V2 publication admission during a load transition. Dispose on the
    /// acquiring thread. Hosts also using V1 atomic files may use the V1 gate alone.</summary>
    public static IDisposable EnterLoadTransition() => FitDiskStorage.EnterDatabaseTransition();

    public long Epoch {
        get {
            using var db = Open(false);
            long epoch = db == null ? 0 : CurrentEpoch(db);
            ObserveEpoch(epoch);
            return epoch;
        }
    }

    public byte[]? Read(string? slotId,string key,int format,long epoch) =>
        Read(slotId,key,format,epoch,out _);

    public byte[]? Read(string? slotId,string key,int format,long epoch,out byte[]? basis) =>
        ReadSnapshot(slotId,key,format,epoch,out _,out basis);

    /// <summary>Probe and capture the publication epoch in one read transaction, even on a miss.</summary>
    public byte[]? ReadCurrent(string? slotId,string key,int format,out long epoch,out byte[]? basis) =>
        ProbeCurrent(slotId,key,format,out epoch,out basis,null);

    /// <summary>Coordinate simultaneous background reader opens while SQLite reconstructs the
    /// WAL index. The gate covers connection initialization only. Writers never acquire it.</summary>
    public byte[]? ReadCurrentOnWorker(string? slotId,string key,int format,out long epoch,
        out byte[]? basis,CancellationToken token) =>
        ProbeCurrent(slotId,key,format,out epoch,out basis,token);

    byte[]? ProbeCurrent(string? slotId,string key,int format,out long epoch,out byte[]? basis,
        CancellationToken? worker) {
        long previous = Interlocked.Read(ref observedEpoch);
        try {
            var data = ReadSnapshot(slotId,key,format,null,out epoch,out basis,worker);
            ObserveEpoch(epoch);
            return data;
        } catch (FitCacheBusyException busy) {
            // WAL activation/recovery can briefly exclude readers. The caller may
            // still solve from its own inputs and try a guarded write; successful
            // return is reserved for a genuine observation of the current store.
            if (previous >= 0) busy.ObservedEpoch = previous;
            if (worker.HasValue) {
                // The first WAL reader may briefly exclude a second connection. Retry the
                // exact read before solving, without holding an open gate or transaction.
                // A peer clear while we could not read must still fence this request.
                var token = worker.Value;
                for (int attempt = 0; attempt < 3; attempt++) {
                    token.ThrowIfCancellationRequested();
                    if (attempt != 0) Thread.Sleep(attempt);
                    try {
                        var data = ReadSnapshot(slotId,key,format,null,out epoch,out basis,token);
                        // With no previous observation, only genesis proves no clear occurred.
                        if (epoch != Math.Max(0,previous)) break;
                        ObserveEpoch(epoch);
                        return data;
                    } catch (FitCacheBusyException) { }
                }
            }
            throw;
        }
    }

    void ObserveEpoch(long epoch) {
        long before = Interlocked.Read(ref observedEpoch);
        while (before < epoch) {
            long actual = Interlocked.CompareExchange(ref observedEpoch,epoch,before);
            if (actual == before) return;
            before = actual;
        }
    }

    byte[]? ReadSnapshot(string? slotId,string key,int format,long? expected,out long epoch,out byte[]? basis,CancellationToken? worker=null) {
        basis = null;
        epoch = 0;
        byte[] keyBytes = DecodeId(key), address = Address(slotId,keyBytes);
        // A single statement observes one WAL snapshot, including epoch, hashes and both
        // byte arrays. No persistent cursor or WAL read mark survives the call.
        var db = worker.HasValue ? TakeWorkerReader(worker.Value) : TakeReader();
        if (db == null) return null;
        try {
            byte[]? payload = null, source = null;
            Entry? entry = null;
            using (var row = db.PrepareProbe(Probe(db.Schema))) {
                row.Bind(1,address);
                row.Bind(2,format);
                row.Bind(3,keyBytes);
                row.Bind(4,db.Schema);
                row.Bind(5,ApplicationId);
                if (!row.Next()) throw new IOException("Unknown fit database generation or schema");
                epoch = row.Int(11);
                if ((!expected.HasValue || epoch == expected.Value) && row.Int(3) != 0) {
                    entry = Entry.From(row);
                    if (Same(entry.Key,keyBytes) && entry.Verified(epoch)) {
                        payload = row.Blob(12);
                        if (entry.BasisId != 0) source = row.Blob(13);
                    }
                }
            }
            ReturnReader(db);
            db = null;
            if (payload == null || !Same(SHA256.HashData(payload),entry!.PayloadHash)) return null;
            if (entry.BasisId != 0 && (source == null || !Same(SHA256.HashData(source),entry.BasisHash))) return null;
            basis = source;
            return payload;
        } finally { db?.Dispose(); }
    }

    // A spare handle keeps SQLite's small page cache warm across worker calls. Renters never
    // retain another reader's transaction. Idle/exit close releases WAL sidecars.
    FitSqlite? TakeWorkerReader(CancellationToken token) {
        token.ThrowIfCancellationRequested();
        var db = RentIdle();
        if (db != null) return db;
        workerOpen.Wait(token);
        try { return TakeReader(); }
        finally { workerOpen.Release(); }
    }

    FitSqlite? TakeReader() {
        return RentIdle() ?? Open(false);
    }

    FitSqlite? RentIdle() {
        FitSqlite? db;
        lock (readerGate) { db = idleReader; idleReader = null; }
        if (db == null || !db.HasMoved()) return db;
        db.Dispose();
        return null;
    }

    void ReturnReader(FitSqlite db) {
        if (db.Schema >= 2 && !Environment.HasShutdownStarted) {
            lock (readerGate) {
                if (idleReader == null) {
                    idleReader = db;
                    idleUntil = Environment.TickCount64 + 2000;
                    if (idleTimer == null) {
                        AppDomain.CurrentDomain.ProcessExit += Closing;
                        idleTimer = new Timer(_ => ReleaseIdle(false),null,2000,Timeout.Infinite);
                    }
                    return;
                }
            }
        }
        db.Dispose();
    }

    void Closing(object? sender,EventArgs args) => ReleaseIdle(true);
    void ReleaseIdle(bool closing) {
        FitSqlite? db;
        lock (readerGate) {
            long delay = idleUntil - Environment.TickCount64;
            if (!closing && delay > 0) { idleTimer?.Change(delay,Timeout.Infinite); return; }
            db = idleReader;
            idleReader = null;
            idleTimer?.Dispose();
            idleTimer = null;
            AppDomain.CurrentDomain.ProcessExit -= Closing;
        }
        db?.Dispose();
    }

    /// <summary>Atomically publish a fit. For migration, insertOnly preserves a checksum-verified
    /// incumbent at this address (including a newer exact key). True means the address is durable.</summary>
    public bool Write(string? slotId,string key,int format,long epoch,byte[] data,byte[]? receipt,
        byte[]? recent,CancellationToken token,bool insertOnly = false,byte[]? basis = null,
        Func<byte[]?,byte[]?>? mergeRecent = null) =>
        WriteWithHistory(slotId,key,format,epoch,data,receipt,recent,null,token,insertOnly,basis,mergeRecent);

    /// <summary>History belongs to this exact receipt and is shared by content across addresses.</summary>
    public bool WriteWithHistory(string? slotId,string key,int format,long epoch,byte[] data,byte[]? receipt,
        byte[]? recent,byte[]? receiptHistory,CancellationToken token,bool insertOnly = false,byte[]? basis = null,
        Func<byte[]?,byte[]?>? mergeRecent = null) {
        if (recent != null && mergeRecent != null) throw new ArgumentException("Supply one recent-history writer");
        token.ThrowIfCancellationRequested();
        var row = Prepare(slotId,key,format,epoch,data,receipt,receiptHistory,basis);
        using var db = Open(true)!;
        db.Run("BEGIN IMMEDIATE");
        RequireEpoch(db,epoch);
        Put(db,row,epoch,insertOnly);
        UpdateRecent(db,recent,mergeRecent);
        Publish(db,token);
        return true;
    }

    /// <summary>Write lossless geometry, preferring equivalent content already stored by this
    /// or an older codec. Compression and hashing finish before the writer transaction.</summary>
    /// <remarks>With compactHistory, a standard absolute fit-codec history packet may use equivalent Brotli bytes.
    /// Unpack returns the exact original snapshot contents. Other history formats are preserved.</remarks>
    public bool WriteGeometryWithHistory(string? slotId,string key,int format,long epoch,byte[] payload,byte[]? source,
        byte[]? receipt,byte[]? receiptHistory,CancellationToken token,Func<byte[]?,byte[]?>? mergeRecent,out int storedDataBytes,bool compactHistory=false) {
        token.ThrowIfCancellationRequested();
        var row = PlanGeometry(slotId,key,format,payload,source,receipt,receiptHistory,compactHistory);
        token.ThrowIfCancellationRequested();
        using var db = Open(true)!;
        db.Run("BEGIN IMMEDIATE");
        RequireEpoch(db,epoch);
        PutGeometry(db,row,epoch,false,out storedDataBytes);
        UpdateRecent(db,null,mergeRecent);
        Publish(db,token);
        return true;
    }

    readonly record struct GeometryRow(byte[] Address,byte[] Key,int Format,FitPayloadCodecV2.GeometryPackets Variants,
        byte[]? Receipt,FitPayloadCodecV2.Versions? Histories);

    // Source-bearing publications commonly differ only in slot/receipt, or only in fitted
    // coordinates. No membership, epoch, key or receipt lives in this weak, per-store memo.
    internal FitPayloadCodecV2.GeometryPackets GeometryForWrite(byte[] payload,byte[]? source) {
        ArgumentNullException.ThrowIfNull(payload);
        if (source == null || source.Length == 0) return FitPayloadCodecV2.GeometryPackets.Create(payload,source);
        if (source.Length > payload.Length) throw new ArgumentException("Source exceeds fit length.",nameof(source));

        byte[] ownedSource;
        FitPayloadCodecV2.Versions? basis = null;
        var weak = Volatile.Read(ref lastGeometry);
        if (weak != null && weak.TryGetTarget(out var previous) && source.AsSpan().SequenceEqual(previous.InputSource)) {
            if (payload.AsSpan().SequenceEqual(previous.Input)) return previous;
            ownedSource = previous.InputSource!;
            basis = previous.Source;
        } else ownedSource = source.AsSpan().ToArray();
        var ownedInput = ReferenceEquals(payload,source) ? ownedSource : payload.AsSpan().ToArray();
        var result = FitPayloadCodecV2.GeometryPackets.Create(ownedInput,ownedSource,basis) with {
            Input=ownedInput,InputSource=ownedSource
        };
        Volatile.Write(ref lastGeometry,new WeakReference<FitPayloadCodecV2.GeometryPackets>(result));
        return result;
    }

    GeometryRow PlanGeometry(string? slotId,string key,int format,byte[] payload,byte[]? source,
        byte[]? receipt,byte[]? history,bool compactHistory) {
        byte[] keyBytes = DecodeId(key);
        return new(Address(slotId,keyBytes),keyBytes,format,GeometryForWrite(payload,source),
            receipt,FitPayloadCodecV2.HistoryVersions(history,compactHistory));
    }

    static bool PutGeometry(FitSqlite db,in GeometryRow input,long epoch,bool insertOnly,out int storedDataBytes) {
        var (address,key,format,variants,receipt,histories) = input;
        var stored = variants.FindStored(db,histories);
        var current = Find(db,address);
        var (data,basis) = variants.Choose(current?.PayloadHash,current?.BasisHash,stored);
        var history = histories?.Matching(current?.HistoryHash) ?? histories?.BestFor(stored);
        storedDataBytes = data.Bytes.Length;
        var stamp = Stamp(address,key,format,epoch,data.Hash,basis?.Hash,receipt,history?.Hash);
        var row = new Prepared(address,key,format,data.Bytes,basis?.Bytes,receipt,history?.Bytes,
            data.Hash,basis?.Hash,history?.Hash,stamp);
        return Put(db,row,epoch,insertOnly,current);
    }

    /// <summary>Import a caller-sized group of independently validated legacy fits. A successful
    /// return fences retirement of all source files, including ones superseded by newer durable rows.
    /// An exception rolls back the entire group. Returns the count inserted, repaired or restored. Payload hashing runs before taking the writer lock.</summary>
    public int ImportBatch(IReadOnlyList<(string? SlotId,string Key,int Format,byte[] Data,byte[]? Receipt,byte[]? History)> fits,
            long epoch,Func<byte[]?,byte[]?>? mergeRecent,CancellationToken token) {
        ArgumentNullException.ThrowIfNull(fits);
        token.ThrowIfCancellationRequested();
        if (fits.Count == 0) return 0;
        var prepared = new Prepared[fits.Count];
        for (int i = 0; i < prepared.Length; i++) {
            token.ThrowIfCancellationRequested();
            var row = fits[i];
            prepared[i] = Prepare(row.SlotId,row.Key,row.Format,epoch,row.Data,row.Receipt,row.History,null);
        }
        using var db = Open(true)!;
        db.Run("BEGIN IMMEDIATE");
        RequireEpoch(db,epoch);
        int changed = 0;
        foreach (var row in prepared) {
            token.ThrowIfCancellationRequested();
            if (Put(db,row,epoch,true)) changed++;
        }
        UpdateRecent(db,null,mergeRecent);
        Publish(db,token);
        return changed;
    }

    /// <summary>Import a group of normalized uncompressed geometry bodies without a source.
    /// A durable incumbent retains its exact key, geometry and history under the InsertOnly rules.</summary>
    /// <remarks>compactHistory opts into the same lossless snapshot representation as WriteGeometryWithHistory.</remarks>
    public int ImportGeometryBatch(IReadOnlyList<(string? SlotId,string Key,int Format,byte[] Data,byte[]? Receipt,byte[]? History)> fits,
            long epoch,Func<byte[]?,byte[]?>? mergeRecent,CancellationToken token,bool compactHistory=false) {
        ArgumentNullException.ThrowIfNull(fits);
        token.ThrowIfCancellationRequested();
        if (fits.Count == 0) return 0;
        var prepared = new GeometryRow[fits.Count];
        for (int i = 0; i < prepared.Length; i++) {
            token.ThrowIfCancellationRequested();
            var row = fits[i];
            prepared[i] = PlanGeometry(row.SlotId,row.Key,row.Format,row.Data,null,row.Receipt,row.History,compactHistory);
        }
        using var db = Open(true)!;
        db.Run("BEGIN IMMEDIATE");
        RequireEpoch(db,epoch);
        int changed = 0;
        foreach (var row in prepared) {
            token.ThrowIfCancellationRequested();
            if (PutGeometry(db,row,epoch,true,out _)) changed++;
        }
        UpdateRecent(db,null,mergeRecent);
        Publish(db,token);
        return changed;
    }

    readonly record struct Prepared(byte[] Address,byte[] Key,int Format,byte[] Data,byte[]? Basis,
        byte[]? Receipt,byte[]? History,byte[] PayloadHash,byte[]? BasisHash,byte[]? HistoryHash,byte[] Stamp);

    static Prepared Prepare(string? slotId,string key,int format,long epoch,byte[] data,byte[]? receipt,
            byte[]? receiptHistory,byte[]? basis) {
        ArgumentNullException.ThrowIfNull(data);
        byte[] keyBytes = DecodeId(key), address = Address(slotId,keyBytes);
        byte[] payloadHash = SHA256.HashData(data);
        byte[]? basisHash = basis == null ? null : SHA256.HashData(basis);
        byte[]? historyHash = receiptHistory == null ? null : SHA256.HashData(receiptHistory);
        var stamp = Stamp(address,keyBytes,format,epoch,payloadHash,basisHash,receipt,historyHash);
        return new(address,keyBytes,format,data,basis,receipt,receiptHistory,payloadHash,basisHash,historyHash,stamp);
    }

    static bool Put(FitSqlite db,in Prepared row,long epoch,bool insertOnly) =>
        Put(db,row,epoch,insertOnly,Find(db,row.Address));

    static bool Put(FitSqlite db,in Prepared row,long epoch,bool insertOnly,Entry? old) {
        var (address,keyBytes,format,data,basis,receipt,receiptHistory,payloadHash,basisHash,historyHash,stamp) = row;
        bool validHeader = old != null && old.Verified(epoch);
        if (insertOnly && validHeader && Load(db,old!,out _) != null) {
            // An interrupted v1 migration can leave the exact legacy receipt beside
            // a schema-1 fit. Restore its genuine snapshot without replacing geometry.
            if (old!.HistoryId == 0 && receiptHistory != null && old.Format == format &&
                    Same(old.Key,keyBytes) && Same(old.Receipt,receipt)) {
                long restored = Intern(db,historyHash!,receiptHistory);
                var restoredStamp = Stamp(address,keyBytes,format,epoch,old.PayloadHash!,old.BasisHash,receipt,historyHash);
                using var update = db.Prepare("UPDATE fits SET h=?,stamp=? WHERE addr=?");
                update.Bind(1,restored);
                update.Bind(2,restoredStamp);
                update.Bind(3,address);
                update.Next();
                ChangeReferences(db,restored,1);
                return true;
            }
            return false;
        }

        long payloadId = Intern(db,payloadHash,data);
        long basisId = basis == null ? 0 : Intern(db,basisHash!,basis);
        long historyId = receiptHistory == null ? 0 : Intern(db,historyHash!,receiptHistory);
        if (!validHeader || !Same(old!.Stamp,stamp) || old.PayloadId != payloadId ||
                old.BasisId != basisId || old.HistoryId != historyId) {
            long templateId = db.Schema == 5 && address[0] != 0 ? TemplateFor(db,keyBytes,ref receipt) : 0;
            using (var update = db.Prepare("INSERT OR REPLACE INTO fits(addr,k,fmt,p,b,receipt,stamp,h) VALUES(?,?,?,?,?,?,?,?)")) {
                update.Bind(1,address);
                if (templateId != 0) update.Bind(2,templateId);
                else update.Bind(2,address[0] == 0 ? null : keyBytes);
                update.Bind(3,format);
                update.Bind(4,payloadId);
                if (basisId == 0) update.Bind(5,null); else update.Bind(5,basisId);
                update.Bind(6,receipt);
                update.Bind(7,stamp);
                if (historyId == 0) update.Bind(8,null); else update.Bind(8,historyId);
                update.Next();
            }
            if (db.Schema == 5 && templateId != (old?.TemplateId ?? 0)) {
                if (templateId != 0) {
                    using var retain = db.Prepare("UPDATE fit_templates SET refs=refs+1 WHERE id=?");
                    retain.Bind(1,templateId);
                    retain.Next();
                }
                if (old?.TemplateId > 0) ReleaseTemplate(db,old.TemplateId);
            }
            // Acquire changed references before releasing old ones. Payload, basis and history may alias.
            if (payloadId != old?.PayloadId) ChangeReferences(db,payloadId,1);
            if (basisId != old?.BasisId) ChangeReferences(db,basisId,1);
            if (historyId != old?.HistoryId) ChangeReferences(db,historyId,1);
            if (old != null) {
                if (old.PayloadId != payloadId) ChangeReferences(db,old.PayloadId,-1);
                if (old.BasisId != basisId) ChangeReferences(db,old.BasisId,-1);
                if (old.HistoryId != historyId) ChangeReferences(db,old.HistoryId,-1);
            }
            return true;
        }
        // A verified incumbent returned above. Reaching this point on an insert-only
        // operation means Intern repaired a damaged object under its original id.
        return insertOnly;
    }

    public IReadOnlyList<(string Id,byte[] Receipt)> Receipts(long epoch,string? afterId,int batchSize) {
        return Scan(epoch,afterId,batchSize,false).Select(row => (row.Id,row.Receipt)).ToArray();
    }

    public IReadOnlyList<(string Id,byte[] Receipt,byte[]? History)> ReceiptsWithHistory(long epoch,string? afterId,int batchSize) =>
        Scan(epoch,afterId,batchSize,true);

    IReadOnlyList<(string Id,byte[] Receipt,byte[]? History)> Scan(long epoch,string? afterId,int batchSize,bool histories) {
        if (batchSize <= 0) throw new ArgumentOutOfRangeException(nameof(batchSize));
        var result = new List<(string,byte[],byte[]?)>();
        var db = TakeReader();
        if (db == null) return result;
        try {
            db.Run("BEGIN");
            // Maintenance can change layouts while a connection is idle. Drop that
            // handle (and its plans) and use the new header from a fresh snapshot.
            if (db.Scalar("PRAGMA user_version") != db.Schema) {
                db.Dispose();
                db = Open(false);
                if (db == null) return result;
                db.Run("BEGIN");
            }
            if (db.Scalar("PRAGMA application_id") != ApplicationId || db.Scalar("PRAGMA user_version") != db.Schema)
                throw new IOException("Fit database identity changed during receipt scan");
            if (CurrentEpoch(db) == epoch) ReadReceiptPage(db,epoch,afterId,batchSize,histories,result);
            db.Run("COMMIT");
            ReturnReader(db);
            db = null;
            return result;
        } finally { db?.Dispose(); }
    }

    static void ReadReceiptPage(FitSqlite db,long epoch,string? afterId,int batchSize,bool histories,
        List<(string,byte[],byte[]?)> result) {
        using var scan = db.PrepareReceiptScan(Select(db.Schema) + " WHERE f.addr>? AND f.receipt IS NOT NULL ORDER BY f.addr");
        scan.Bind(1,afterId == null ? new byte[] { 1 } : Address(afterId,Array.Empty<byte>()));
        // A page usually refers to just a handful of distinct snapshots.
        var byId = new Dictionary<long,byte[]?>();
        while (result.Count < batchSize && scan.Next()) {
            var entry = Entry.From(scan);
            if (entry.Address.Length != 33 || entry.Address[0] != 1 || !entry.Verified(epoch)) continue;
            byte[]? history = null;
            if (histories && entry.HistoryId != 0 && !byId.TryGetValue(entry.HistoryId,out history)) {
                // Null means a legacy row never stored a snapshot. A damaged, formerly
                // present snapshot must not borrow unrelated current history from the caller.
                history = LoadBlob(db,entry.HistoryId,entry.HistoryHash) ?? Array.Empty<byte>();
                byId.Add(entry.HistoryId,history);
            }
            result.Add((Convert.ToHexString(entry.Address.AsSpan(1)),entry.Receipt!,history));
        }
    }

    public byte[]? ReadRecent() {
        using var db = Open(false);
        if (db == null) { ObserveEpoch(0); return null; }
        db.Run("BEGIN");
        ObserveEpoch(CurrentEpoch(db));
        return Recent(db);
    }

    static byte[]? Recent(FitSqlite db) {
        using var row = db.Prepare("SELECT recent,recent_hash FROM state WHERE id=1");
        if (!row.Next()) return null;
        var recent = row.Blob(0);
        return recent != null && Same(SHA256.HashData(recent),row.Blob(1)) ? recent : null;
    }

    public void WriteRecent(byte[] data,long epoch,CancellationToken token,bool onlyIfAbsent = false) {
        ArgumentNullException.ThrowIfNull(data);
        token.ThrowIfCancellationRequested();
        using var db = Open(true)!;
        db.Run("BEGIN IMMEDIATE");
        RequireEpoch(db,epoch);
        SetRecent(db,data,onlyIfAbsent);
        Publish(db,token);
    }

    /// <summary>Merge opaque history hints under the same writer lock as fit publication.
    /// Return null from the callback to preserve the current bytes.</summary>
    public void MergeRecent(Func<byte[]?,byte[]?> merge,long epoch,CancellationToken token) {
        ArgumentNullException.ThrowIfNull(merge);
        token.ThrowIfCancellationRequested();
        using var db = Open(true)!;
        db.Run("BEGIN IMMEDIATE");
        RequireEpoch(db,epoch);
        UpdateRecent(db,null,merge);
        Publish(db,token);
    }

    public long Clear(CancellationToken token) {
        token.ThrowIfCancellationRequested();
        using var db = Open(true)!;
        db.Run("BEGIN IMMEDIATE");
        long next = checked(WriterEpoch(db) + 1);
        long count = db.Scalar("SELECT count(*) FROM fits");
        db.Run("DELETE FROM fits");
        if (db.Schema == 5) db.Run("DELETE FROM fit_templates");
        db.Run("DELETE FROM objects");
        db.Run("DELETE FROM payloads");
        using (var state = db.Prepare("UPDATE state SET epoch=?,recent=NULL,recent_hash=NULL WHERE id=1")) {
            state.Bind(1,next);
            state.Next();
        }
        Publish(db,token);
        ObserveEpoch(next);
        // Best effort after durability. Long-running foreign readers may pin old pages;
        // SQLite will recycle/checkpoint them as their snapshots finish.
        try { db.Run("PRAGMA wal_checkpoint(TRUNCATE)"); } catch (IOException) { }
        return count;
    }

    FitSqlite? Open(bool create) {
        var parent = Path.GetDirectoryName(directory);
        if (parent != null) FitDiskStorage.NoLink(parent);
        FitDiskStorage.NoLink(directory);
        if (!Directory.Exists(directory)) {
            if (!create) return null;
            Directory.CreateDirectory(directory);
        }
        FitDiskStorage.NoLink(path);
        if (!create && !File.Exists(path)) return null;
        FitDiskStorage.NoLink(path + "-journal");
        FitDiskStorage.NoLink(path + "-wal");
        FitDiskStorage.NoLink(path + "-shm");
        var db = new FitSqlite(path,create);
        try {
            long id = db.Scalar("PRAGMA application_id");
            // An interrupted first open can leave an empty file before the schema transaction.
            if (id == 0 && db.Scalar("SELECT count(*) FROM sqlite_master") == 0) {
                if (!create) { db.Dispose(); return null; }
                Initialize(db);
            }
            // Initialization may have completed on a peer between the two header probes.
            if (id == 0) id = db.Scalar("PRAGMA application_id");
            long schema = db.Scalar("PRAGMA user_version");
            if (id != ApplicationId || schema is not (1 or 2 or 3 or 4 or 5))
                throw new IOException("Unrecognized fit database schema");
            db.Schema = (int)schema;
            if (create) {
                using (var mode = db.Prepare("PRAGMA journal_mode=WAL")) {
                    if (!mode.Next() || mode.Text(0) != "wal") throw new IOException("Fit database WAL unavailable");
                }
                // Truncate the WAL when SQLite resets it after a checkpoint. This controls
                // transient journal space; it does not limit records or database size.
                db.Run("PRAGMA journal_size_limit=0");
                if (db.Schema == 1) Upgrade(db);
            }
            return db;
        } catch { db.Dispose(); throw; }
    }

    static void Initialize(FitSqlite db) {
        db.Run("PRAGMA auto_vacuum=FULL");
        db.Run("BEGIN IMMEDIATE");
        // A peer may have initialized the same path while this connection was acquiring the writer lock.
        if (db.Scalar("PRAGMA application_id") == 0 && db.Scalar("SELECT count(*) FROM sqlite_master") == 0) {
            db.Run("CREATE TABLE state(id INTEGER PRIMARY KEY,epoch INTEGER NOT NULL,recent BLOB,recent_hash BLOB)");
            db.Run("INSERT INTO state(id,epoch) VALUES(1,0)");
            // Keep mutable refcounts apart from the potentially large immutable bytes.
            db.Run("CREATE TABLE objects(id INTEGER PRIMARY KEY,hash BLOB NOT NULL UNIQUE,refs INTEGER NOT NULL)");
            db.Run("CREATE TABLE payloads(id INTEGER PRIMARY KEY,data BLOB NOT NULL)");
            db.Run("CREATE TABLE fits(addr BLOB PRIMARY KEY,k BLOB,fmt INTEGER NOT NULL,p INTEGER NOT NULL,b INTEGER,receipt BLOB,stamp BLOB NOT NULL,h INTEGER) WITHOUT ROWID");
            db.Run($"PRAGMA application_id={ApplicationId}");
            db.Run("PRAGMA user_version=2");
        }
        db.Run("COMMIT");
    }

    static void Upgrade(FitSqlite db) {
        db.Run("BEGIN IMMEDIATE");
        long version = db.Scalar("PRAGMA user_version");
        if (db.Scalar("PRAGMA application_id") != ApplicationId || version is not (1 or 2))
            throw new IOException("Fit database schema changed before upgrade");
        if (version == 1) {
            db.Run("ALTER TABLE fits ADD COLUMN h INTEGER");
            db.Run("PRAGMA user_version=2");
        }
        db.Run("COMMIT");
        db.Schema = 2;
    }

    // SQLite accepts values of other storage classes in an INTEGER column. Never
    // coerce a damaged text/negative epoch into a valid generation (especially zero).
    static long CurrentEpoch(FitSqlite db) =>
        db.Scalar("SELECT epoch FROM state WHERE id=1 AND typeof(epoch)='integer' AND epoch>=0");

    // Recheck the schema and store identity under the writer lock. A peer may have
    // upgraded the store between opening the handle and BEGIN IMMEDIATE.
    static long WriterEpoch(FitSqlite db) {
        if (db.Schema < 2 || db.Scalar("PRAGMA user_version") != db.Schema || db.Scalar("PRAGMA application_id") != ApplicationId)
            throw new IOException("Fit database schema changed during publication");
        return CurrentEpoch(db);
    }

    static void RequireEpoch(FitSqlite db,long epoch) {
        if (WriterEpoch(db) != epoch) throw new OperationCanceledException("Fit cache was cleared");
    }

    static void Publish(FitSqlite db,CancellationToken token) {
        // Admission is the cancellation boundary. An already-admitted write owns the
        // SQLite writer transaction; Clear cannot overtake it. Never make the load hook
        // hold/wait on the UI gate during a filesystem flush or WAL checkpoint.
        using (EnterLoadTransition()) token.ThrowIfCancellationRequested();
        db.Run("COMMIT");
    }

    static byte[] DecodeId(string id) {
        if (id == null || id.Length != 64) throw new ArgumentException("Expected SHA-256 hex");
        return Convert.FromHexString(id);
    }

    static byte[] Address(string? slotId,byte[] keyBytes) {
        var address = new byte[33];
        address[0] = (byte)(slotId == null ? 0 : 1);
        (slotId == null ? keyBytes : DecodeId(slotId)).CopyTo(address,1);
        return address;
    }

    static byte[] Stamp(byte[] address,byte[] key,int format,long epoch,byte[] payload,byte[]? basis,byte[]? receipt,byte[]? history) {
        var result = new byte[32];
        WriteStamp(address,key,format,epoch,payload,basis,receipt,history,result);
        return result;
    }

    static void Append(ref Span<byte> tail,ReadOnlySpan<byte> bytes) {
        bytes.CopyTo(tail);
        tail = tail[bytes.Length..];
    }

    static void WriteStamp(byte[] address,byte[] key,int format,long epoch,byte[] payload,byte[]? basis,
        byte[]? receipt,byte[]? history,Span<byte> result) {
        Span<byte> head = stackalloc byte[14];
        BinaryPrimitives.WriteInt32LittleEndian(head,format);
        BinaryPrimitives.WriteInt64LittleEndian(head[4..],epoch);
        head[12] = (byte)(basis == null ? 0 : 1);
        head[13] = (byte)((receipt == null ? 0 : 1) | (history == null ? 0 : 2));
        long length = (long)head.Length + address.Length + key.Length + payload.Length
            + (basis?.Length ?? 0) + (history?.Length ?? 0) + (receipt?.Length ?? 0);
        // Short rows can be authenticated with one native hash invocation. Arbitrary
        // long receipts retain streaming SHA-256 and never require a contiguous copy.
        if (length <= 512) {
            Span<byte> input = stackalloc byte[(int)length];
            head.CopyTo(input);
            var tail = input[head.Length..];
            Append(ref tail,address);
            Append(ref tail,key);
            Append(ref tail,payload);
            Append(ref tail,basis);
            Append(ref tail,history);
            Append(ref tail,receipt);
            SHA256.HashData(input,result);
            return;
        }
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        hash.AppendData(head);
        hash.AppendData(address);
        hash.AppendData(key);
        hash.AppendData(payload);
        if (basis != null) hash.AppendData(basis);
        if (history != null) hash.AppendData(history);
        if (receipt != null) hash.AppendData(receipt);
        hash.GetHashAndReset(result);
    }

    static bool Same(byte[]? a,byte[]? b) =>
        a != null && b != null && a.AsSpan().SequenceEqual(b);

    // LEFT JOIN preserves the old reference ids if a damaged object record is missing.
    const string Columns = "f.addr,f.k,f.fmt,f.p,f.b,f.receipt,f.stamp,p.hash,b.hash,";
    const string Joins = " LEFT JOIN objects p ON p.id=f.p LEFT JOIN objects b ON b.id=f.b";
    const string HistoryJoin = " LEFT JOIN objects h ON h.id=f.h";
    // Schema 5 factors only exact shared bytes. A dangling template must fail closed,
    // including at a key-addressed slot where a NULL key otherwise has special meaning.
    const string TemplateJoin = " LEFT JOIN fit_templates t ON t.id=f.k AND typeof(f.k)='integer'";
    const string TemplateColumns = "f.addr,CASE WHEN typeof(f.k)='integer' THEN coalesce(t.k,x'') ELSE f.k END," +
        "f.fmt,f.p,f.b,CASE WHEN t.id IS NULL OR f.receipt IS NULL THEN f.receipt " +
        "ELSE CAST(t.prefix||f.receipt AS BLOB) END,f.stamp,p.hash,b.hash,";
    const string TemplateSelect = "SELECT " + TemplateColumns + "f.h,h.hash,CASE WHEN typeof(f.k)='integer' THEN f.k ELSE 0 END " +
        "FROM fits f" + TemplateJoin + Joins + HistoryJoin;
    static string Select(int version) => version == 5 ? TemplateSelect : version >= 2 ?
        "SELECT " + Columns + "f.h,h.hash FROM fits f" + Joins + HistoryJoin :
        "SELECT " + Columns + "NULL,NULL FROM fits f" + Joins;

    static string Probe(int version) {
        const string tail = " FROM state s LEFT JOIN fits f ON f.addr=? AND f.fmt=? AND (f.k=? OR f.k IS NULL)" + Joins;
        const string end = " LEFT JOIN payloads pd ON pd.id=f.p LEFT JOIN payloads bd ON bd.id=f.b" +
            " WHERE s.id=1 AND typeof(s.epoch)='integer' AND s.epoch>=0" +
            " AND (SELECT user_version FROM pragma_user_version)=? AND (SELECT application_id FROM pragma_application_id)=?";
        if (version == 5) return TemplateProbe;
        return version >= 2 ?
            "SELECT " + Columns + "f.h,h.hash,s.epoch,pd.data,bd.data" + tail + HistoryJoin + end :
            "SELECT " + Columns + "NULL,NULL,s.epoch,pd.data,bd.data" + tail + end;
    }

    // The address-keyed probe decodes just one template by integer primary key. Entry.Key
    // is compared with the complete requested key before any packet is copied to managed memory.
    const string TemplateProbe = "SELECT " + TemplateColumns + "f.h,h.hash,s.epoch,pd.data,bd.data " +
        "FROM state s LEFT JOIN fits f ON f.addr=? AND f.fmt=? AND (f.k=? OR f.k IS NULL OR typeof(f.k)='integer')" +
        TemplateJoin + Joins + HistoryJoin + " LEFT JOIN payloads pd ON pd.id=f.p LEFT JOIN payloads bd ON bd.id=f.b" +
        " WHERE s.id=1 AND typeof(s.epoch)='integer' AND s.epoch>=0" +
        " AND (SELECT user_version FROM pragma_user_version)=? AND (SELECT application_id FROM pragma_application_id)=?";

    sealed record Entry(byte[] Address,byte[] Key,int Format,long PayloadId,long BasisId,byte[]? Receipt,
        byte[]? Stamp,byte[]? PayloadHash,byte[]? BasisHash,long HistoryId,byte[]? HistoryHash,long TemplateId) {
        internal static Entry From(FitSqlite.Command row,bool withTemplate=false) {
            var address = row.Blob(0) ?? Array.Empty<byte>();
            var key = row.Blob(1) ?? (address.Length == 33 && address[0] == 0 ? address[1..] : Array.Empty<byte>());
            return new(address,key,(int)row.Int(2),row.Int(3),row.Int(4),row.Blob(5),row.Blob(6),row.Blob(7),row.Blob(8),row.Int(9),row.Blob(10),
                withTemplate ? row.Int(11) : 0);
        }

        internal bool Verified(long epoch) {
            if (Address.Length != 33 || Key.Length != 32 || PayloadHash?.Length != 32 || Stamp?.Length != 32 ||
                (BasisId == 0 ? BasisHash != null : BasisHash?.Length != 32) ||
                (HistoryId == 0 ? HistoryHash != null : HistoryHash?.Length != 32)) return false;
            Span<byte> digest = stackalloc byte[32];
            WriteStamp(Address,Key,Format,epoch,PayloadHash,BasisHash,Receipt,HistoryHash,digest);
            return digest.SequenceEqual(Stamp);
        }
    }

    static Entry? Find(FitSqlite db,byte[] address) {
        using var get = db.Prepare(Select(db.Schema) + " WHERE f.addr=?");
        get.Bind(1,address);
        return get.Next() ? Entry.From(get,db.Schema == 5) : null;
    }

    static long TemplateFor(FitSqlite db,byte[] key,ref byte[]? receipt) {
        using var lookup = db.Prepare("SELECT id,prefix FROM fit_templates WHERE k=?");
        lookup.Bind(1,key);
        if (!lookup.Next()) return 0;
        if (receipt != null) {
            var prefix = lookup.Blob(1);
            if (prefix == null || !receipt.AsSpan().StartsWith(prefix)) return 0;
            if (prefix.Length != 0) receipt = receipt.AsSpan(prefix.Length).ToArray();
        }
        return lookup.Int(0);
    }

    static void ReleaseTemplate(FitSqlite db,long id) {
        using (var release = db.Prepare("UPDATE fit_templates SET refs=refs-1 WHERE id=?")) {
            release.Bind(1,id);
            release.Next();
        }
        using var drop = db.Prepare("DELETE FROM fit_templates WHERE id=? AND refs<=0");
        drop.Bind(1,id);
        drop.Next();
    }

    static byte[]? Load(FitSqlite db,Entry entry,out byte[]? basis) {
        basis = null;
        var data = LoadBlob(db,entry.PayloadId,entry.PayloadHash);
        if (data == null || entry.BasisId == 0) return data;
        basis = LoadBlob(db,entry.BasisId,entry.BasisHash);
        return basis == null ? null : data;
    }

    static byte[]? LoadBlob(FitSqlite db,long id,byte[]? hash) {
        using var get = db.Prepare("SELECT data FROM payloads WHERE id=?");
        get.Bind(1,id);
        if (!get.Next()) return null;
        var data = get.Blob(0);
        return data != null && Same(SHA256.HashData(data),hash) ? data : null;
    }

    static long Intern(FitSqlite db,byte[] hash,byte[] data) {
        long id = 0;
        const string from = "SELECT o.id,p.data FROM objects o";
        const string lookup = " LEFT JOIN payloads p ON p.id=o.id WHERE o.hash=?1";
        // The exact digest still selects the object when different hashes share a prefix.
        const string bucket = from + " INDEXED BY object_prefix" + lookup;
        string query = db.Schema switch {
            4 or 5 => bucket + " AND substr(o.hash,1,4)=substr(?1,1,4)",
            3 => bucket + " AND substr(o.hash,1,8)=substr(?1,1,8)",
            _ => from + lookup
        };
        using (var get = db.Prepare(query)) {
            get.Bind(1,hash);
            if (get.Next()) {
                id = get.Int(0);
                if (Same(data,get.Blob(1))) return id;
            }
        }
        if (id == 0) {
            using var add = db.Prepare("INSERT INTO objects(hash,refs) VALUES(?,0)");
            add.Bind(1,hash);
            add.Next();
            id = db.Scalar("SELECT last_insert_rowid()");
        }
        using var write = db.Prepare("INSERT OR REPLACE INTO payloads(id,data) VALUES(?,?)");
        write.Bind(1,id);
        write.Bind(2,data);
        write.Next();
        return id;
    }

    static void ChangeReferences(FitSqlite db,long id,int change) {
        if (id == 0) return;
        using (var update = db.Prepare("UPDATE objects SET refs=refs+? WHERE id=?")) {
            update.Bind(1,change);
            update.Bind(2,id);
            update.Next();
        }
        if (change >= 0) return;
        using (var drop = db.Prepare("DELETE FROM payloads WHERE id=? AND NOT EXISTS(SELECT 1 FROM objects WHERE id=? AND refs>0)")) {
            drop.Bind(1,id);
            drop.Bind(2,id);
            drop.Next();
        }
        using var clean = db.Prepare("DELETE FROM objects WHERE id=? AND refs<=0");
        clean.Bind(1,id);
        clean.Next();
    }

    static void UpdateRecent(FitSqlite db,byte[]? recent,Func<byte[]?,byte[]?>? merge) {
        if (merge != null) recent = merge(Recent(db));
        if (recent != null) SetRecent(db,recent,false);
    }

    static void SetRecent(FitSqlite db,byte[] data,bool onlyIfAbsent) {
        var hash = SHA256.HashData(data);
        using var update = db.Prepare("UPDATE state SET recent=?,recent_hash=? WHERE id=1 AND " +
            (onlyIfAbsent ? "recent IS NULL" : "(recent_hash IS NOT ? OR recent IS NOT ?)"));
        update.Bind(1,data);
        update.Bind(2,hash);
        if (!onlyIfAbsent) { update.Bind(3,hash); update.Bind(4,data); }
        update.Next();
    }
}
