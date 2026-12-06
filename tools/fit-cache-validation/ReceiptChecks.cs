using System.Collections.Immutable;
using System.Numerics;
using System.Security.Cryptography;
using System.Text;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime.Contracts;

internal static class ReceiptChecks {
    internal static void Run(FitStore store) {
        static string Hash(string key) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(key)));
        var fits = new FitOutput(true, ImmutableArray.Create(Vector3.Zero), ImmutableArray.Create(Vector3.UnitZ));
        var history = new List<OutfitKey>();
        var saved = new Dictionary<string,OutfitKey[]>();
        var epoch = store.Epoch;
        for (int i = 0; i < 16; i++) {
            var outfit = OutfitKey.Of("sample", new[]{ "slot" + i });
            var slot = new FitSlot(outfit, "piece", "context");
            var row = new FitReceipt(slot, Hash("sig/" + i));
            store.Remember(outfit);
            history.Insert(0, outfit);
            if (!store.Write(Hash("fit/" + i), fits, 1, epoch, default, row))
                throw new Exception("Receipt fixture could not be written");
            saved.Add(slot.Id, history.Take(12).ToArray());
        }
        // Additional sightings and a duplicate write must not re-date older records.
        store.Remember(OutfitKey.Of("sample", new[] { "later" }));
        var lastSlot = new FitSlot(history[0], "piece", "context");
        if (!store.Write(Hash("fit/15"), fits, 1, epoch, default, new(lastSlot, Hash("sig/15"))))
            throw new Exception("Repeated receipt write failed");
        foreach (var receipt in store.ReadReceipts()) {
            if (saved.Remove(receipt.Slot.Id, out var expected) && !expected.SequenceEqual(receipt.Recent))
                throw new Exception("Per-record write-time outfit history changed");
        }
        if (saved.Count != 0) throw new Exception("Missing receipt");
        CorruptSnapshot(store,lastSlot);
        MixedHistory(store);
    }

    static void MixedHistory(FitStore store) {
        // Keep this regression executable with the pinned cores that predate the opt-in.
        var write = typeof(FitCacheDatabaseV2).GetMethods().SingleOrDefault(m => m.Name=="WriteGeometryWithHistory"
            && m.GetParameters().Length==12 && m.GetParameters()[^1].ParameterType==typeof(bool));
        if (write == null) return;
        var import = typeof(FitCacheDatabaseV2).GetMethods().Single(m => m.Name=="ImportGeometryBatch"
            && m.GetParameters().Length==5 && m.GetParameters()[^1].ParameterType==typeof(bool));
        string Id(string label) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes("receipt-wire/"+label)));
        var database = new FitCacheDatabaseV2(store.DirectoryPath);
        long epoch = database.Epoch;
        byte[] mesh = [3,7];
        byte[] receipt = [11];
        byte[] encodedMesh = FitPayloadCodecV2.Pack(mesh,null).Data;
        byte[] Snapshot(string label) {
            using var bytes = new MemoryStream();
            using var w = new BinaryWriter(bytes);
            w.Write((byte)12);
            for (int outfit = 0; outfit < 12; outfit++) {
                w.Write("TestShape"+(outfit%3));
                w.Write(string.Join("\n",Enumerable.Range(0,14).Select(i =>
                    label+"_ApparelDefinition_"+((outfit*3+i)%17)+"_Material"+(i%4))));
            }
            return bytes.ToArray();
        }
        byte[] Read(string slot) => database.ReceiptsWithHistory(epoch,null,512)
            .Single(r => r.Id==Id(slot)).History ?? throw new Exception("Missing mixed receipt");
        void Check(string slot,byte[] expected) {
            if (!Read(slot).SequenceEqual(expected)) throw new Exception("History representation changed: "+slot);
        }
        void Old(string name,byte[] wire) =>
            database.WriteWithHistory(Id(name),Id("key/"+name),5,epoch,encodedMesh,receipt,null,wire,default);
        void Current(string name,byte[] wire,bool compact) {
            object?[] args = [Id(name),Id("key/"+name),5,epoch,mesh,null,receipt,wire,default(CancellationToken),null,0,compact];
            if (!Equals(write.Invoke(database,args),true)) throw new Exception("History geometry write failed");
        }
        int Batch(string name,byte[] wire,bool compact) {
            var rows = new[]{(Id(name),Id("key/"+name),5,mesh,receipt,wire)};
            return (int)import.Invoke(database,[rows,epoch,null,default(CancellationToken),compact])!;
        }
        byte[] first = Snapshot("upgrade"), old = FitPayloadCodecV2.Pack(first,null).Data;
        Old("old-first",old);
        Current("upgrade",old,true);
        if (Batch("bulk-upgrade",old,true)!=1) throw new Exception("Legacy history import did not publish");
        Check("old-first",old); Check("upgrade",old); Check("bulk-upgrade",old);

        byte[] second = Snapshot("downgrade"), original = FitPayloadCodecV2.Pack(second,null).Data;
        Current("new-first",original,true);
        byte[] compact = Read("new-first");
        if (compact.Length>=original.Length || !FitPayloadCodecV2.Unpack(compact,null).SequenceEqual(second))
            throw new Exception("Fixture failed to create a smaller equivalent history");
        if (Batch("new-bulk",original,true)!=1) throw new Exception("Compact batch did not publish");
        Check("new-bulk",compact);
        Old("old-after-new",original); // A downgraded writer inserts its original packet.
        Current("old-after-new",original,true);
        Current("new-first",original,true);
        if (Batch("new-first",old,true)!=0) throw new Exception("InsertOnly replaced the existing history");
        Check("old-after-new",original); Check("new-first",compact);
        Current("no-opt-in",original,false); Check("no-opt-in",original);
        byte[] opaque = [0xFF,3,0];
        Current("opaque",opaque,false); Check("opaque",opaque);

        // Input arrays belong to the public caller. Mutating one key between two opt-in
        // calls must invalidate its weakly cached compressed alternative.
        var mutable = FitPayloadCodecV2.Pack(Snapshot("mutable"),null).Data;
        Current("before-mutation",mutable,true);
        var before = Read("before-mutation");
        if (!FitPayloadCodecV2.Unpack(before,null).SequenceEqual(Snapshot("mutable")))
            throw new Exception("First mutable snapshot changed");
        Array.Fill(mutable,(byte)0xCC);
        mutable[0] = 1;
        System.Buffers.Binary.BinaryPrimitives.WriteInt32LittleEndian(mutable.AsSpan(1),int.MaxValue-2048);
        Current("after-mutation",mutable,true);
        Check("after-mutation",mutable); Check("before-mutation",before);
        var malformed = original.Concat(new byte[]{0}).ToArray();
        if (Batch("invalid-opt-in",malformed,true)!=1) throw new Exception("Opaque history import failed");
        Check("invalid-opt-in",malformed);
        if (Batch("opaque-bulk",opaque,false)!=1) throw new Exception("Opaque batch was skipped");
        Check("opaque-bulk",opaque);
        var longHistory = Enumerable.Range(0,200).SelectMany(i => Snapshot("large"+(i%7))).ToArray();
        var longWire = FitPayloadCodecV2.Pack(longHistory,null).Data;
        Current("large",longWire,true);
        if (!FitPayloadCodecV2.Unpack(Read("large"),null).SequenceEqual(longHistory))
            throw new Exception("Long write-time snapshot failed to restore");

        using var sql = new SharedFigureRuntime.FitSqlite(Path.Combine(store.DirectoryPath,"fits.sqlite3"),false);
        foreach (var (packet,expected) in new[]{(old,3L),(compact,2L),(original,2L),(opaque,2L)}) {
            using var q = sql.Prepare("SELECT refs,(SELECT count(*) FROM fits WHERE h=o.id) FROM objects o WHERE hash=?");
            q.Bind(1,SHA256.HashData(packet));
            if (!q.Next() || q.Int(0)!=expected || q.Int(1)!=expected)
                throw new Exception("Mixed-history object reference mismatch");
        }
    }

    static void CorruptSnapshot(FitStore store,FitSlot slot) {
        using var db = new SharedFigureRuntime.FitSqlite(Path.Combine(store.DirectoryPath,"fits.sqlite3"),true);
        long id;
        byte[] original;
        using (var select = db.Prepare("SELECT p.id,p.data FROM fits f JOIN payloads p ON p.id=f.h WHERE f.addr=?")) {
            select.Bind(1,Convert.FromHexString("01"+slot.Id));
            if (!select.Next()) throw new Exception("Missing receipt snapshot fixture");
            id=select.Int(0);
            original=select.Blob(1)!;
        }
        void SetBytes(byte[] bytes) {
            using var set=db.Prepare("UPDATE payloads SET data=? WHERE id=?");
            set.Bind(1,bytes);set.Bind(2,id);set.Next();
        }
        SetBytes(new byte[]{255});
        try {
            if (store.ReadRecent().Count==0) throw new Exception("Missing independent global history");
            var damaged=store.ReadReceipts().Single(r=>r.Slot.Id==slot.Id);
            if (damaged.Recent.Length!=0) throw new Exception("Corrupt per-record history borrowed current global hints");
        } finally { SetBytes(original); }
    }
}
