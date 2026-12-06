using System.Collections.Immutable;
using System.Diagnostics;
using System.Numerics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime.Contracts;

internal static class Program
{
    static string install = "", saves = "";
    static int vertices;
    static bool sparse;
    static FitOutput? basis;

    static FitOutput Fixture(int variant)
    {
        if (!sparse) return Output(variant);
        var raw = basis ??= Output(123456);
        int i = variant % vertices;
        var p = raw.Positions[i]; p.X = BitConverter.Int32BitsToSingle(0x3F000000 + (variant & 0x7FFFFF));
        var n = raw.Normals[i]; n.Z = -0.25f;
        return new(true, raw.Positions.SetItem(i, p), raw.Normals.SetItem(i, n));
    }

    static FitStore Open()
    {
#if BASELINE
        return new FitStore(saves);
#else
        return new FitStore(install, saves);
#endif
    }

    static string Hash(string value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value)));
    static string Key(int row, int revision = 0) => Hash($"key/{row}/{revision}");
    static FitReceipt Receipt(int row, int revision = 0)
    {
        var outfit = OutfitKey.Of("shape", new[] { "inner", $"outer{row}" });
        return new(new(outfit, $"outer{row}", "standing", 1), Hash($"signature/{row}/{revision}"));
    }

    // Finite float32 samples, including signed zero. One variant can be shared by many exact keys.
    static FitOutput Output(int variant)
    {
        var points = ImmutableArray.CreateBuilder<Vector3>(vertices);
        var normals = ImmutableArray.CreateBuilder<Vector3>(vertices);
        var random = new Random(variant);
        for (int i = 0; i < vertices; i++)
        {
            points.Add(new(i == 0 ? -0.0f : random.NextSingle(), random.NextSingle(), random.NextSingle()));
            normals.Add(new(random.NextSingle(), random.NextSingle(), random.NextSingle()));
        }
        return new(true, points.MoveToImmutable(), normals.MoveToImmutable());
    }

    static void Check(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }

    static bool Equal(Vector3 a, Vector3 b) =>
        BitConverter.SingleToInt32Bits(a.X) == BitConverter.SingleToInt32Bits(b.X) &&
        BitConverter.SingleToInt32Bits(a.Y) == BitConverter.SingleToInt32Bits(b.Y) &&
        BitConverter.SingleToInt32Bits(a.Z) == BitConverter.SingleToInt32Bits(b.Z);

    static void Exact(FitOutput? got, FitOutput expected)
    {
        Check(got != null && got.ValidFor(vertices), "Expected a valid fit");
        for (int i = 0; i < vertices; i++)
            Check(Equal(got!.Positions[i], expected.Positions[i]) && Equal(got.Normals[i], expected.Normals[i]),
                $"Different IEEE-754 bits at vertex {i}");
    }

    static byte[] Sheet(string key, FitOutput output)
    {
        using var stream = new MemoryStream();
        using var w = new BinaryWriter(stream);
        w.Write(1); w.Write(key); w.Write(vertices); w.Write(false);
        w.Write(.0625f); w.Write(1f); w.Write(8); w.Write("[]");
        foreach (var v in output.Positions.Concat(output.Normals)) { w.Write(v.X); w.Write(v.Y); w.Write(v.Z); }
        w.Flush(); return stream.ToArray();
    }

    static byte[] Sealed(byte[] body) => SHA256.HashData(body).Concat(body).ToArray();

    static void Seed(FitStore store, int rows, int variants)
    {
        var epoch = store.Epoch;
#if !BASELINE
        // Same internal writer used by FitWork.Execute with the original immutable source.
        var rawSource = basis ??= Output(123456);
        var mesh = new Geometry(rawSource.Positions, rawSource.Normals, Array.Empty<int>(), "fixture-source");
#endif
        for (int i = 0; i < rows; i++)
        {
            var receipt = Receipt(i);
            store.Remember(receipt.Slot.Outfit);
            var output = Fixture(i % variants);
#if BASELINE
            bool saved = store.Write(Key(i), output, vertices, epoch, default, receipt);
#else
            bool saved = store.Write(Key(i), output, vertices, epoch, default, receipt, mesh);
#endif
            Check(saved, $"Write rejected at {i}");
        }
        Console.WriteLine(JsonSerializer.Serialize(new { rows, variants, vertices, writes = store.Commits }));
    }

    static void Bench(FitStore store, int rows, int variants)
    {
        // Fixture generation, ordering and verification are excluded from the timers.
        var keys = Enumerable.Range(0, rows).Select(i => (Key(i), Receipt(i).Slot)).ToArray();
        var order = Enumerable.Range(0, rows).ToArray();
        new Random(42).Shuffle(order);
        var samples = new List<double>(rows);
        double Pass(int rounds)
        {
            samples.Clear();
            for (int round = 0; round < rounds; round++)
                foreach (int i in order)
                {
                    long start = Stopwatch.GetTimestamp();
#if BASELINE
                    var hit = store.Read(keys[i].Item1, vertices, store.Epoch, keys[i].Slot);
#else
                    var hit = store.ReadCurrent(keys[i].Item1, vertices, keys[i].Slot, out _);
#endif
                    samples.Add(Stopwatch.GetElapsedTime(start).TotalMilliseconds);
                    if (round == 0) Exact(hit, Fixture(i % variants));
                    else Check(hit?.Positions.Length == vertices, "Missing a warm record");
                }
            samples.Sort();
            return samples[(int)Math.Ceiling(samples.Count * .95) - 1];
        }

        double firstP95 = Pass(1);
        double warmP95 = Pass(3);
        GC.Collect(); GC.WaitForPendingFinalizers(); GC.Collect();
        using var process = Process.GetCurrentProcess(); process.Refresh();
        Console.WriteLine(JsonSerializer.Serialize(new {
            firstVisitP95ms = firstP95, warmP95ms = warmP95, firstHits = rows, warmHits = 3 * rows,
            rssBytes = process.WorkingSet64, peakRssBytes = process.PeakWorkingSet64
        }));
    }

    static void CoreSemantics(FitStore store)
    {
        var e = store.Epoch;
        var a = Output(22); var b = Output(33);
        var slot = Receipt(1); var other = Receipt(2);
        store.Remember(slot.Slot.Outfit);
        Check(store.Write(Key(1), a, vertices, e, default, slot), "First write failed");
        long writes = store.Commits;
        Check(store.Write(Key(1), a, vertices, e, default, slot) && store.Commits == writes, "Duplicate write committed");
        Check(store.Write(Key(2), a, vertices, e, default, other), "Second reference failed");
        Check(store.Write(Key(1,1), b, vertices, e, default, Receipt(1,1)), "Slot replacement failed");
        Check(store.Read(Key(1), vertices, e, slot.Slot) == null, "Old slot key hit after replacement");
        Check(store.Read(Key(1,1), vertices + 1, e, slot.Slot) == null, "Wrong vertex count hit");
        Exact(store.Read(Key(1,1), vertices, e, slot.Slot), b);
        Exact(store.Read(Key(2), vertices, e, other.Slot), a);
        Check(store.ReadRecent().Contains(slot.Slot.Outfit), "Outfit history disappeared");
        Check(store.ReadReceipts().Any(r => r.Slot == slot.Slot && r.Signature == Receipt(1,1).Signature), "Missing receipt");

        var raw = Sheet(Key(3), a); var seal = Sealed(raw);
        bool Valid(byte[] bytes) => bytes.AsSpan().SequenceEqual(seal);
        var sheetSlot = Receipt(3);
        Check(store.WriteSheet(Key(3), e, Valid, () => raw, sheetSlot), "Sheet write failed");
        writes = store.Commits;
        Check(store.WriteSheet(Key(3), e, Valid, () => throw new Exception("Encoded duplicate"), sheetSlot)
            && writes == store.Commits, "Duplicate sheet committed");
        var newSession = Open();
        Check(newSession.ReadSheet(Key(3), e, sheetSlot.Slot)?.SequenceEqual(seal) == true, "Sheet changed across reopen");
        Exact(newSession.Read(Key(2), vertices, e, other.Slot), a);
        Check(newSession.ReadSheet(Key(2), e, other.Slot) == null &&
            newSession.Read(Key(3), vertices, e, sheetSlot.Slot) == null, "Cross-format hit");

        using (var cancel = new CancellationTokenSource())
        {
            cancel.Cancel();
            try { Check(!store.Write(Key(4), b, vertices, e, cancel.Token, Receipt(4)), "Cancelled write committed"); }
            catch (OperationCanceledException) { }
            Check(store.Read(Key(4), vertices, e, Receipt(4).Slot) == null, "Cancelled data published");
        }
        newSession.Clear();
        Check(store.Epoch > e && store.Read(Key(2), vertices, e, other.Slot) == null, "Stale epoch hit");
        try { Check(!store.Write(Key(4), b, vertices, e, default, Receipt(4)), "Stale worker committed"); }
        catch (OperationCanceledException) { }
        Check(store.Read(Key(4), vertices, store.Epoch, Receipt(4).Slot) == null, "Stale write resurrected");
        Console.WriteLine("exact bits, duplicate, replacement, shared data, count, reopen, receipts, sheet, epoch and cancellation passed");
    }

    static void LegacySeed(FitStore store)
    {
        store.Clear();
        store.Clear();
        long e = store.Epoch;
        var o = Output(9);
        var r = Receipt(33);
        store.Remember(r.Slot.Outfit);
        Check(store.Write(Key(31), o, vertices, e, default), "legacy v5 key");
        Check(store.Write(Key(32), o, vertices, e, default, Receipt(32)), "legacy v5 receipt");
        var raw = Sheet(Key(33), o);
        Check(store.WriteSheet(Key(33), e, file => file.SequenceEqual(Sealed(raw)), () => raw, r), "legacy v15");
        Check(store.Write(Key(34), o, vertices, e, default), "legacy bad digest fixture");
        Check(store.Write(Key(35), o, vertices, e, default), "legacy stale epoch fixture");
        var root = Path.Combine(saves, "ClothingFitCache59");
        var broken = Path.Combine(root, Key(34) + ".fit");
        using (var f = File.OpenWrite(broken)) { f.Position = 42; f.WriteByte(99); }
        var stale = Path.Combine(root, Key(35) + ".fit");
        var bytes = File.ReadAllBytes(stale);
        BitConverter.GetBytes(e - 1).CopyTo(bytes, 36);
        SHA256.HashData(bytes.AsSpan(32)).CopyTo(bytes, 0);
        File.WriteAllBytes(stale, bytes);
        File.WriteAllText(Path.Combine(root,"seen.json"), JsonSerializer.Serialize(new[]{Receipt(99).Slot.Outfit}));
        File.WriteAllText(Path.Combine(root,"unrelated.txt"), "keep");
        Console.WriteLine("genuine v5 and v15 seeded");
    }

    static void Migrate(FitStore store)
    {
        var e = store.Epoch;
        var o = Output(9);
        Exact(store.Read(Key(31), vertices, e), o);
        Exact(store.Read(Key(32), vertices, e, Receipt(32).Slot), o);
        Check(store.ReadSheet(Key(33), e, Receipt(33).Slot)?.SequenceEqual(Sealed(Sheet(Key(33),o))) == true, "legacy v15 changed");
        Check(store.Read(Key(34), vertices, e) == null, "corrupt legacy hit");
        Check(store.Read(Key(35), vertices, e) == null, "stale legacy hit");
        Check(store.ReadRecent().Contains(Receipt(99).Slot.Outfit), "legacy seen.json lost");
        Check(store.ReadReceipts().Any(r => r.Slot == Receipt(32).Slot), "legacy receipt lost");
        Check(File.ReadAllText(Path.Combine(saves, "ClothingFitCache59", "unrelated.txt")) == "keep", "unknown file touched");
        Console.WriteLine("legacy raw/slotted, epoch, byte-exact v15, invalid digest and unknown file passed");
    }

    sealed class Kernel : IFitKernel
    {
        public string CacheContract => "fixture";
        public int Calls;
        public FitOutput Solve(FitInput input, CancellationToken token)
        {
            Interlocked.Increment(ref Calls);
            return new(true, input.Source.Positions, input.Source.Normals);
        }
    }
    static void Work(FitStore store, bool denied)
    {
        var o = Output(1);
        var mesh = new Geometry(o.Positions, o.Normals, Array.Empty<int>(), "fixture");
        var kernel = new Kernel();
        var receipt = Receipt(1);
        var input = new FitInput(kernel.CacheContract, "engine", "policy", receipt.Slot.Outfit, mesh, mesh,
            ImmutableArray<Geometry>.Empty) { Receipt = receipt };
        WorkState Run(bool warm)
        {
            var work = new FitWork(store,kernel);
            if(warm) work.StartWarm(TimeSpan.FromSeconds(10));
            Check(work.Submit(input,warm) == WorkState.Queued, "submission failed");
            WorkResult? got = null;
            var watch = Stopwatch.StartNew();
            while(!got.HasValue && watch.Elapsed.TotalSeconds < 12) { work.Pump((_,r) => got = r); Thread.Sleep(1); }
            Check(got.HasValue, "worker timed out");
            Exact(got!.Value.Output,o);
            return got.Value.State;
        }
        if(denied) Check(Run(false) == WorkState.MemoryOnly, "not memory-only on an unwritable install");
        else Check(Run(true) == WorkState.Solved && Run(false) == WorkState.Disk && kernel.Calls == 1,
            "runtime did not hit the warm worker's fit");
        Console.WriteLine(denied ? "read-only install: memory-only" : "warm worker -> runtime disk hit");
    }

    // Called in a killable child. Wait until SQLite has a rollback journal before SIGKILL from the driver.
    static void Hold(FitStore store)
    {
        var epoch = store.Epoch;
#if !BASELINE && !PREVIOUS
        var db = new FitCacheDatabaseV2(Path.Combine(install,"ClothingFitCache59"));
        var raw = new byte[8*1024*1024];
        new Random(783).NextBytes(raw);
        db.Write(Receipt(0).Slot.Id,Key(0,1),5,epoch,raw,null,null,default,mergeRecent:old=>{
            File.WriteAllText(Path.Combine(Path.GetDirectoryName(install)!,"writer-in-tx"),"");
            Thread.Sleep(TimeSpan.FromSeconds(45)); return old;
        });
        throw new Exception("Interrupted transaction reached COMMIT");
#else
        using var gate = FitCacheStorageV1.EnterLoadTransition();
        var task = Task.Run(() => store.Write(Key(0,1), Output(99), vertices, epoch, default, Receipt(0,1)));
        Console.WriteLine("publication gate held");
        Console.Out.Flush();
        if (task.Wait(TimeSpan.FromSeconds(40))) throw new Exception("Writer did not wait at publication gate");
#endif
    }

    static void Race(FitStore store, int rows)
    {
        string control = Path.GetDirectoryName(install)!;
        File.WriteAllText(Path.Combine(control, "ready-" + Environment.ProcessId), "");
        var timer = Stopwatch.StartNew();
        while (!File.Exists(Path.Combine(control, "go")) && timer.Elapsed.TotalSeconds < 15) Thread.Sleep(2);
        Check(File.Exists(Path.Combine(control, "go")), "Timed out waiting for other process");
        Seed(store, rows, 1);
    }

#if !BASELINE
    static void CheckPlanLifetime(FitStore store) {
        var fields=System.Reflection.BindingFlags.Instance|System.Reflection.BindingFlags.NonPublic;
        if(typeof(FitCacheDatabaseV2).GetMethod("GeometryForWrite",fields)==null)return;
        var databaseField=typeof(FitStore).GetFields(fields).Single(f=>f.FieldType==typeof(FitCacheDatabaseV2));
        var database=databaseField.GetValue(store)!;
        var planField=typeof(FitCacheDatabaseV2).GetFields(fields).Single(f=>f.FieldType.IsGenericType
            &&f.FieldType.GetGenericTypeDefinition()==typeof(WeakReference<>)
            &&f.FieldType.GetGenericArguments()[0].Name=="GeometryPackets");
        var raw=Output(321);
        var geometry=new Geometry(raw.Positions,raw.Normals,Array.Empty<int>(),"plan-fixture");
        var one=Output(322);var two=Output(323);
        long first=store.Epoch;
        Check(store.Write(Key(51),one,vertices,first,default,Receipt(51),geometry),"first planned geometry");
        store.Clear();
        long next=store.Epoch;
        Check(next>first&&store.Read(Key(51),vertices,next,Receipt(51).Slot)==null,"cleared geometry still served");
        Check(store.Write(Key(52),one,vertices,next,default,Receipt(52),geometry),"republish after clear");
        Exact(store.Read(Key(52),vertices,next,Receipt(52).Slot),one);
        // Only the public persistence path creates the plan. Reflection observes weak
        // reachability without taking a strong reference to the target before collection.
        var weak=planField.GetValue(database)??throw new Exception("Producer never installed a weak plan");
        GC.Collect(GC.MaxGeneration,GCCollectionMode.Forced,true,true);GC.WaitForPendingFinalizers();
        GC.Collect(GC.MaxGeneration,GCCollectionMode.Forced,true,true);
        if((bool)weak.GetType().GetMethod("TryGetTarget")!.Invoke(weak,new object?[1])!)
            throw new Exception("Persisted geometry preparation stayed strongly reachable");
        Check(store.Write(Key(53),two,vertices,next,default,Receipt(53),geometry),"new geometry after collection");
        Exact(store.Read(Key(52),vertices,next,Receipt(52).Slot),one);
        Exact(store.Read(Key(53),vertices,next,Receipt(53).Slot),two);
        GC.KeepAlive(database);
        Console.WriteLine("Geometry plan released by forced GC, clear removed the old generation, both restored meshes exact");
    }
#endif

    static void Replace(FitStore store, int rows)
    {
        var o = Output(33);
        long epoch = store.Epoch;
        for(int i = 0; i < rows; i++)
        {
            Check(store.Write(Key(i,1), o, vertices, epoch, default, Receipt(i,1)), "Failed to replace slot");
            Check(store.Read(Key(i), vertices, epoch, Receipt(i).Slot) == null, "Obsolete exact key hit");
        }
    }

    static void Repair(FitStore store)
    {
        long e = store.Epoch;
        var r = Receipt(0);
        Check(store.Read(Key(0), vertices, e, r.Slot) == null, "Corrupt content surfaced as a hit");
        var output = Output(0);
        Check(store.Write(Key(0), output, vertices, e, default, r), "Could not regenerate corrupt content");
        Exact(store.Read(Key(0), vertices, e, r.Slot), output);
    }

    public static int Main(string[] args)
    {
        string mode = args[0]; install = args[1]; saves = args[2];
        int rows = int.Parse(args[3]); vertices = int.Parse(args[4]); int variants = int.Parse(args[5]);
        sparse = args.Length > 6 && args[6] == "sparse";
        var store = Open();
        switch(mode)
        {
            case "seed": Seed(store, rows, variants); break;
            case "bench": Bench(store, rows, variants); break;
            case "regress":
                CoreSemantics(store);
#if CODEC_CHECKS
                CodecChecks.Run();
                CheckPlanLifetime(Open());
#endif
#if RECEIPT_CHECKS
                ReceiptChecks.Run(Open()); Console.WriteLine("per-receipt historical windows verified");
#endif
#if GATE_CHECKS
                GateChecks.Run(); Console.WriteLine("publication gate admission, exclusion and cancellation verified");
#endif
#if WRITER_CHECKS
                WriterChecks.Run(Open()); Console.WriteLine("writer memory/count budgets, retries, ordering, joining and drainage verified");
#endif
                break;
            case "receipt-windows":
                Console.WriteLine(JsonSerializer.Serialize(store.ReadReceipts().OrderBy(r => r.Slot.Id)
                    .Select(r => new { r.Slot.Id, r.Signature, r.Recent })));
                break;
#if !BASELINE
            case "drain-auto":
                // Historical build targets also include providers without a task-returning
                // migration API. Invoke the actual startup method only for this fixture.
                var method=typeof(FitStore).GetMethod("StartMigration",
                    System.Reflection.BindingFlags.Instance|System.Reflection.BindingFlags.NonPublic);
                if(method?.Invoke(store,null) is not Task importing)
                    throw new InvalidOperationException("Expected the task-returning startup migration");
                importing.GetAwaiter().GetResult();
                Console.WriteLine(JsonSerializer.Serialize(new { commits = store.Commits }));
                break;
            case "drain-legacy":
                store.MigrateLegacy();
                Console.WriteLine(JsonSerializer.Serialize(new { commits = store.Commits }));
                break;
            case "verify-import":
                var generation = store.Epoch;
                for (int i = 0; i < rows; i++) {
                    var slot = Receipt(i).Slot;
                    if (i == 32) {
                        Check(store.Read(Key(i), vertices, generation, slot) == null, "Superseded legacy fit hit");
                        Exact(store.Read(Key(i,1), vertices, generation, slot), Output(77));
                    } else Exact(store.Read(Key(i), vertices, generation, slot), Output(i % variants));
                }
                Console.WriteLine(JsonSerializer.Serialize(new { verified = rows, supersededMiss = true }));
                break;
#endif
            case "legacy": LegacySeed(store); break;
            case "migrate": Migrate(store); break;
            case "work": Work(store,false); break;
            case "denied": Work(store,true); break;
            case "missing":
                Check(store.Read(Key(777), vertices, store.Epoch, Receipt(777).Slot) == null, "Fabricated exact-key hit"); break;
            case "hold": Hold(store); break;
            case "race": Race(store,rows); break;
            case "replace": Replace(store,rows); break;
            case "repair": Repair(store); break;
            case "newer":
                Check(store.Write(Key(32,1), Output(77), vertices, store.Epoch, default, Receipt(32,1)), "incumbent write"); break;
            case "prefer-newer":
                var epoch = store.Epoch;
                Check(store.Read(Key(32), vertices, epoch, Receipt(32).Slot) == null, "Stale imported over newer incumbent");
                Exact(store.Read(Key(32,1), vertices, epoch, Receipt(32).Slot), Output(77));
                Check(store.ReadReceipts().Any(r => r.Signature == Receipt(32,1).Signature), "Newer receipt replaced");
                break;
            case "recover":
                var e = store.Epoch;
                Exact(store.Read(Key(0), vertices, e, Receipt(0).Slot), Output(0));
                Check(store.Read(Key(0,1), vertices, e, Receipt(0).Slot) == null, "Dead writer published");
                Check(store.Write(Key(0,1), Output(99), vertices, e, default, Receipt(0,1)), "Cannot write after interruption");
                break;
            default: throw new ArgumentException(mode);
        }
        return 0;
    }
}
