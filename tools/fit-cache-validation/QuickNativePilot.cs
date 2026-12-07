using System.Collections.Immutable;
using System.Diagnostics;
using System.Numerics;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime;
#if !BASELINE
using SharedFigureRuntime.Contracts;
#endif

internal static partial class NativeCachePilot {
    static FitStore Open(string root, string profile) {
#if BASELINE
        // The shipped UAT constructor takes the player's global data root shared by saves.
        return new FitStore(Path.Combine(root, "player-data"));
#else
        return new FitStore(root, Path.Combine(root, profile));
#endif
    }
    static object FromWitness(Case item) {
        var raw = item.Expected;
        if (item.Sample.Fmt == 5) {
            int half = raw.Length / 2;
            var p = MemoryMarshal.Cast<byte,Vector3>(raw.AsSpan(0, half)).ToArray().ToImmutableArray();
            var n = MemoryMarshal.Cast<byte,Vector3>(raw.AsSpan(half)).ToArray().ToImmutableArray();
            return new FitOutput(true, p, n);
        }
        Require(item.Sample.Fmt == 15 && raw[0] == 1, "Unknown sheet fixture");
        var wire = new byte[100 + raw.Length];
        System.Buffers.Binary.BinaryPrimitives.WriteInt32LittleEndian(wire.AsSpan(32), 1);
        wire[36] = 64;
        Encoding.ASCII.GetBytes(item.Sample.Key, wire.AsSpan(37,64));
        raw.AsSpan(1).CopyTo(wire.AsSpan(101));
        SHA256.HashData(wire.AsSpan(32), wire.AsSpan(0,32));
        return wire;
    }
    static FitStore Writer(string root, Case item) {
        var writer = Open(root, "writer-save");
        // Each caller supplies the exact session history for this publication.
        // UAT captures its remembered history internally, the current API also accepts a snapshot.
        foreach (var outfit in item.Sample.History.Reverse()) writer.Remember(outfit);
        return writer;
    }
    static void CheckReceipts(IReadOnlyList<FitReceipt> rows, IReadOnlyDictionary<string,Case> wanted) {
        Require(rows.Count == wanted.Count, "Changed number of receipts");
        var seen = new HashSet<string>();
        foreach (var row in rows) {
            var id = row.Slot.Id;
            Require(seen.Add(id) && wanted.TryGetValue(id, out var c) &&
                row.SupportedFormat && row.Signature == c.Sample.Signature &&
                row.Recent.SequenceEqual(c.Sample.History), "Wrong receipt, signature, or ordered history");
        }
    }
    static Case Fresh(Case source) => source with { Slot = source.Slot with {} };
#if !BASELINE
    static void AuditAddresses(string root, Case[] cases, bool warmControl) {
        var field = typeof(FitSlot).GetField("ids", BindingFlags.Static | BindingFlags.NonPublic)!;
        var ids = (ConditionalWeakTable<FitSlot,string>)field.GetValue(null)!;
        if (warmControl) _ = cases[0].Slot.Id;
        Require(cases.All(c => !ids.TryGetValue(c.Slot,out _)), "Pre-hashed timed slot");
        foreach (string profile in new[]{"save-A","save-B"}) {
            var c = Fresh(cases[0]);
            Require(!ids.TryGetValue(c.Slot,out _), "Already hashed on entering profile");
            Verify(c,Read(Open(root,profile),c));
            Require(ids.TryGetValue(c.Slot,out var id) && id==c.Sample.Slot, "First read did not compute its address");
        }
        Require(cases.All(c => !ids.TryGetValue(c.Slot,out _)), "First pass slot already hashed");
    }
#endif
    static void Main(string[] args) {
        string action = args[0], root = args[1], fixture = args[2];
        var os = args[3];
        Require((os == "windows" && OperatingSystem.IsWindows() && RuntimeInformation.ProcessArchitecture == Architecture.X64) ||
                (os == "linux" && OperatingSystem.IsLinux()), "Unexpected native platform");
        var cases = JsonSerializer.Deserialize<Witness[]>(File.ReadAllText(Path.Combine(fixture,"cases.json")), CaseOptions)!
            .Select(w => Load(w, fixture)).ToArray();
        Require(cases.Length > 0 && cases.Select(c => c.Sample.Slot).Distinct().Count() == cases.Length, "Invalid fixtures");
        var wanted = cases.ToDictionary(c => c.Sample.Slot);
#if !BASELINE
        if (action is "address-audit" or "address-control") {
            AuditAddresses(root,cases,action=="address-control");
            return;
        }
#endif
        if (action == "seed") {
            foreach (var c in cases) {
                var writer = Writer(root, c);
                Require(Publish(writer, c, new FitReceipt(c.Slot,c.Sample.Signature), FromWitness(c)) &&
                        writer.Commits == 1, "Fresh seed did not commit");
            }
            CheckReceipts(Open(root,"seed-reopen").ReadReceipts(), wanted);
            return;
        }
        Require(action == "measure", "Unknown action");
        int seed = int.Parse(args[4]);
        new Random(seed).Shuffle(cases);
        using var process = Process.GetCurrentProcess();
        var cpu = process.TotalProcessorTime;
        long allocated = GC.GetTotalAllocatedBytes(true);
        var read = new List<double>(); var repeat = new List<double>();
        var write = new List<double>(); var duplicate = new List<double>(); var writerSetup = new List<double>();
        long start = Stopwatch.GetTimestamp();
        var store = Open(root,"save-A");
        var first = Read(store,Fresh(cases[0]));
        double firstMs = Elapsed(start);
        Verify(cases[0],first);
        start = Stopwatch.GetTimestamp();
        var second = Open(root,"save-B");
        object next = Read(second,Fresh(cases[0]));
        double crossMs = Elapsed(start);
        Verify(cases[0],next);
        foreach (var samples in new[]{read, repeat}) foreach (var c in cases) {
            start = Stopwatch.GetTimestamp();
            object result = Read(second,c);
            samples.Add(Elapsed(start));
            Verify(c,result);
        }
        foreach (var c in cases) Require(c.Slot.Id == c.Sample.Slot, "Wrong witness address");
        start = Stopwatch.GetTimestamp();
        var receipts = second.ReadReceipts();
        double scan = Elapsed(start);
        CheckReceipts(receipts, wanted);
        Require(store.Commits == 0 && second.Commits == 0, "Unexpected write during read");
        int wrongKeys = 0, added = 0;
        foreach (var c in cases.Take(24)) {
            var w = c.Sample;
            var wrong = (w.Key[0]=='A' ? "B" : "A") + w.Key[1..];
            object? bad = w.Fmt == 5 ? (object?)second.Read(wrong,c.Expected.Length/24,0,c.Slot) : second.ReadSheet(wrong,0,c.Slot);
            Require(bad == null, "Wrong key hit"); wrongKeys++;
            var value = Read(second,c);
            var receipt = new FitReceipt(c.Slot with {Context="QuickPilot"+added}, w.Signature);
            start = Stopwatch.GetTimestamp();
            var writer = Writer(root,c);
            writerSetup.Add(Elapsed(start));
            start = Stopwatch.GetTimestamp();
            bool ok = Publish(writer,c,receipt,value);
            write.Add(Elapsed(start));
            Require(ok && writer.Commits == 1, "New write failed");
            var opens = writer.WriteOpens;
            start = Stopwatch.GetTimestamp();
            ok = Publish(writer,c,receipt,value);
            duplicate.Add(Elapsed(start));
            Require(ok && writer.Commits == 1 && writer.WriteOpens == opens, "Duplicate opened a writer");
            wanted.Add(receipt.Slot.Id,c);
            added++;
        }
        var reopened = Open(root,"save-C");
        CheckReceipts(reopened.ReadReceipts(),wanted);
        foreach (var c in cases) Verify(c,Read(reopened,c));
        Require(reopened.Commits == 0, "Cross-save miss/write");
        string native = "UAT per-slot files"; string? sqlite = null; long schema = 0, linked = 0;
#if !BASELINE
        using var db = new FitSqlite(Path.Combine(root,"ClothingFitCache59","fits.sqlite3"),false);
        schema = db.Scalar("PRAGMA user_version");
        if (schema == 5) linked = db.Scalar("SELECT count(*) FROM fits WHERE typeof(k)='integer'");
        var module = process.Modules.Cast<ProcessModule>().First(m => os=="windows" ?
            m.ModuleName.Equals("winsqlite3.dll",StringComparison.OrdinalIgnoreCase) :
            m.ModuleName.StartsWith("libsqlite3.so",StringComparison.Ordinal));
        native = module.FileName;
        if (os == "windows") Require(string.Equals(Path.GetDirectoryName(native), Environment.SystemDirectory,
            StringComparison.OrdinalIgnoreCase), "Expected Windows system winsqlite3.dll");
        using var version = db.Prepare("select sqlite_version()"); Require(version.Next(),"No version"); sqlite=version.Text(0);
#endif
        process.Refresh();
        Console.WriteLine(JsonSerializer.Serialize(new {schema, linked, native, sqlite, seed, cases=cases.Length,
            os=RuntimeInformation.OSDescription, runtime=RuntimeInformation.FrameworkDescription, firstMs, crossMs,
            order=cases.Select(c=>c.Sample.Slot).ToArray(),
            read, repeat, scan, write, writerSetup, duplicate, added, wrongKeys, reopenedReceipts=wanted.Count,
            cpuMs=(process.TotalProcessorTime-cpu).TotalMilliseconds, peakWorkingSet=process.PeakWorkingSet64,
            allocatedBytes=GC.GetTotalAllocatedBytes(true)-allocated}));
    }
}
