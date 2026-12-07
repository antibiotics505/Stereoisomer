using System.Diagnostics;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime;
using SharedFigureRuntime.Contracts;

// Portable worker for native_pilot.py. All writes go to the driver's disposable install.
internal static partial class NativeCachePilot {
    sealed record Witness(string Slot, string Key, int Fmt, string Shape, string Defs,
        string Target, string Context, int Index, string Signature, string RawBody, OutfitKey[] History);
    sealed record Case(Witness Sample, FitSlot Slot, string Previous, byte[] Expected);
    static readonly JsonSerializerOptions CaseOptions = new() { PropertyNameCaseInsensitive = true };
    static void Require(bool condition, string reason) {
        if (!condition) throw new InvalidDataException(reason);
    }
    static double Elapsed(long start) => Stopwatch.GetElapsedTime(start).TotalMilliseconds;
    static Case Load(Witness sample, string fixture) {
        var slot = new FitSlot(new(sample.Shape, sample.Defs), sample.Target, sample.Context, sample.Index);
#if !QUICK_NATIVE
        Require(slot.Id == sample.Slot, "Witness slot address differs");
#endif
        var previous = Convert.FromHexString(sample.Slot);
        for (int i = previous.Length - 1; i >= 0; i--) if (previous[i]-- != 0) break;
        return new(sample, slot, Convert.ToHexString(previous), File.ReadAllBytes(Path.Combine(fixture, sample.RawBody)));
    }
    static object Read(FitStore store, Case item) {
        var w = item.Sample;
#if BASELINE
        object? data = w.Fmt switch {
            5 => store.Read(w.Key, item.Expected.Length / 24, 0, item.Slot),
            15 => store.ReadSheet(w.Key, 0, item.Slot),
            _ => throw new InvalidDataException("Unsupported witness format")
        };
        return data ?? throw new InvalidDataException("Exact UAT provider miss");
#else
        long epoch;
        object? data = w.Fmt switch {
            5 => store.ReadCurrent(w.Key, item.Expected.Length / 24, item.Slot, out epoch, CancellationToken.None),
            15 => store.ReadSheet(w.Key, item.Slot, null, out epoch, CancellationToken.None),
            _ => throw new InvalidDataException("Unsupported witness format")
        };
        return epoch == 0 && data != null ? data : throw new InvalidDataException("Exact provider miss");
#endif
    }
    static void Verify(Case item, object result) {
        var expected = item.Expected;
        if (result is FitOutput panel) {
            int split = expected.Length / 2;
            Require(MemoryMarshal.AsBytes(panel.Positions.AsSpan()).SequenceEqual(expected.AsSpan(0, split)) &&
                MemoryMarshal.AsBytes(panel.Normals.AsSpan()).SequenceEqual(expected.AsSpan(split)), "Panel bits changed");
        } else {
            var wire = (byte[])result;
            Require(expected.Length > 0 && expected[0] == 1 && wire.Length == 100 + expected.Length &&
                System.Buffers.Binary.BinaryPrimitives.ReadInt32LittleEndian(wire.AsSpan(32)) == 1 && wire[36] == 64 &&
                System.Text.Encoding.ASCII.GetString(wire, 37, 64) == item.Sample.Key &&
                wire.AsSpan(0, 32).SequenceEqual(SHA256.HashData(wire.AsSpan(32))) &&
                wire.AsSpan(101).SequenceEqual(expected.AsSpan(1)), "Sheet wire changed");
        }
    }
    static bool Publish(FitStore store, Case item, FitReceipt receipt, object result) {
        var w = item.Sample;
#if BASELINE
        if (result is FitOutput panel) return store.Write(w.Key, panel, item.Expected.Length / 24, 0, default, receipt);
        var sheet = (byte[])result;
        return store.WriteSheet(w.Key, 0, other => other.AsSpan().SequenceEqual(sheet), () => sheet.AsSpan(32).ToArray(), receipt);
#else
        if (result is FitOutput panel)
            return store.Write(w.Key, panel, item.Expected.Length / 24, 0, default, receipt, null, deferred:true, history:w.History);
        var sheet = (byte[])result;
        return store.WriteSheet(w.Key, 0, other => other.AsSpan().SequenceEqual(sheet), () => sheet.AsSpan(32).ToArray(), receipt,
            () => null, history:w.History, deferred:true);
#endif
    }
#if !QUICK_NATIVE
    static void Main(string[] args) {
        if (args.Length > 0 && args[0] == "acl") { ReadOnlyPilot(args); return; }
        string install = args[0], fixture = args[1];
        int seed = int.Parse(args[2]);
        bool windows = args[3] == "windows";
        Require(windows == OperatingSystem.IsWindows(), "Platform label does not match host");
        if (windows) Require(Environment.Is64BitProcess, "Run the 64-bit Windows .NET host");
        using var manifest = JsonDocument.Parse(File.ReadAllText(Path.Combine(fixture, "samples.json")));
        var cases = manifest.RootElement.GetProperty("samples").Deserialize<Witness[]>(CaseOptions)!
            .Select(w => Load(w, fixture)).ToArray();
        new Random(seed).Shuffle(cases);
        var cache = Path.Combine(install, "ClothingFitCache59");
        var p = Process.GetCurrentProcess();
        var cpu = p.TotalProcessorTime;
        var allocations = GC.GetTotalAllocatedBytes(true);
        var collections = Enumerable.Range(0, 3).Select(GC.CollectionCount).ToArray();
        long start = Stopwatch.GetTimestamp();
        var store = new FitStore(install, Path.Combine(install, "first-profile"));
        var first = Read(store, cases[0]);
        double firstMs = Elapsed(start);
        Verify(cases[0], first);
        var db = new FitCacheDatabaseV2(cache);
        const BindingFlags flags = BindingFlags.NonPublic | BindingFlags.Static;
        var parse = typeof(FitStore).GetMethod("Receipt", flags)!.CreateDelegate<Func<string, byte[], FitReceipt?>>();
        var decode = typeof(FitStore).GetMethod("DecodeReceiptHistory", flags)!.CreateDelegate<Func<byte[], OutfitKey[]>>();
        var encode = typeof(FitStore).GetMethod("Metadata", flags)!.CreateDelegate<Func<FitReceipt,byte[]?>>();
        var prior = typeof(FitStore).GetMethod("LegacyMetadata", flags)!.CreateDelegate<Func<FitReceipt,byte[]?>>();
        var read = new List<double>(); var receiptMs = new List<double>();
        var write = new List<double>(); var duplicate = new List<double>();
        var second = new FitStore(install, Path.Combine(install, "second-profile"));
        start = Stopwatch.GetTimestamp(); first = Read(second, cases[0]);
        double crossSaveMs = Elapsed(start);
        Verify(cases[0], first);
        for (int pass = 0; pass < 4; pass++) foreach (var item in cases) {
            start = Stopwatch.GetTimestamp();
            var result = Read(second, item);
            read.Add(Elapsed(start));
            Verify(item, result);
            start = Stopwatch.GetTimestamp();
            var rows = db.ReceiptsWithHistory(0, item.Previous, 1);
            Require(rows.Count == 1 && rows[0].Id == item.Slot.Id && rows[0].History != null, "Receipt address/history missing");
            var receipt = parse(rows[0].Id, rows[0].Receipt);
            var history = decode(rows[0].History!);
            receiptMs.Add(Elapsed(start));
            Require(receipt != null && receipt.Slot == item.Slot && receipt.Signature == item.Sample.Signature && receipt.SupportedFormat &&
                (rows[0].Receipt.AsSpan().SequenceEqual(encode(receipt)) || rows[0].Receipt.AsSpan().SequenceEqual(prior(receipt))) &&
                history.SequenceEqual(item.Sample.History), "Receipt or ordered history mismatch");
        }
        Require(store.Commits == 0 && second.Commits == 0, "Read wrote to the install");
        var added = new List<(FitReceipt Receipt, Case Item)>();
        foreach (var item in cases.Take(48)) {
            var w = item.Sample;
            var wrong = (w.Key[0] == 'F' ? "0" : "F") + w.Key[1..];
            Require(db.Read(item.Slot.Id, wrong, w.Fmt, 0) == null, "Wrong key hit");
            var receipt = new FitReceipt(item.Slot with { Context = "NativePilot" + added.Count }, w.Signature);
            var value = Read(second, item);
            start = Stopwatch.GetTimestamp();
            bool saved = Publish(second, item, receipt, value);
            write.Add(Elapsed(start));
            Require(saved && second.Commits == added.Count + 1, "New publication did not commit");
            start = Stopwatch.GetTimestamp(); saved = Publish(second, item, receipt, value);
            duplicate.Add(Elapsed(start));
            Require(saved && second.WriteOpens == added.Count + 1 && second.PublishAttempts == added.Count + 1,
                "Duplicate publication entered writer");
            added.Add((receipt,item));
        }
        var reopened = new FitStore(install, Path.Combine(install, "third-profile"));
        var byId = reopened.ReadReceipts().ToDictionary(x => x.Slot.Id);
        foreach (var (receipt, item) in added) Require(byId.TryGetValue(receipt.Slot.Id, out var saved) &&
            saved.Signature == receipt.Signature && saved.Recent.SequenceEqual(item.Sample.History), "New per-record Recent lost");
        var dll = p.Modules.Cast<ProcessModule>().First(m => windows ? m.ModuleName.Equals("winsqlite3.dll", StringComparison.OrdinalIgnoreCase) :
            m.ModuleName.StartsWith("libsqlite3.so", StringComparison.Ordinal));
        if (windows) Require(string.Equals(Path.GetDirectoryName(dll.FileName), Environment.SystemDirectory,
            StringComparison.OrdinalIgnoreCase), "Expected Windows system SQLite");
        using var connection = new FitSqlite(Path.Combine(cache, "fits.sqlite3"), false);
        using var version = connection.Prepare("select sqlite_version()");
        Require(version.Next(), "SQLite version unavailable");
        p.Refresh();
        Console.WriteLine(JsonSerializer.Serialize(new { windows, os = RuntimeInformation.OSDescription,
            runtime = RuntimeInformation.FrameworkDescription, native = dll.FileName, sqlite = version.Text(0),
            schema = connection.Scalar("PRAGMA user_version"), checkedCases = cases.Length, seed,
            firstProviderMs = firstMs, crossSaveFirstProviderMs = crossSaveMs, read, receiptMs, write, duplicate,
            commits = second.Commits, orderedNewReceipts = added.Count, allocatedBytes = GC.GetTotalAllocatedBytes(true) - allocations,
            gc = Enumerable.Range(0, 3).Select(i => GC.CollectionCount(i) - collections[i]),
            cpuMs = (p.TotalProcessorTime - cpu).TotalMilliseconds, peakWorkingSet = p.PeakWorkingSet64 }));
    }
#endif
}
