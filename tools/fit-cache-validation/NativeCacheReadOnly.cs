using System.Diagnostics;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime;

// Private test entry point. All paths are newly created by readonly_pilot.py.
internal static partial class NativeCachePilot {
    static void ReadOnlyPilot(string[] args) {
        if (args[1] == "prepare") {
            string main = args[2];
            using var writer = new FitSqlite(main, true);
            // Force a complete WAL frame while retaining the fixture's original schema.
            int initial = checked((int)writer.Scalar("PRAGMA user_version"));
            writer.Run("PRAGMA journal_mode=WAL");
            writer.Run("BEGIN IMMEDIATE");
            writer.Run($"PRAGMA user_version={initial+1}");
            writer.Run($"PRAGMA user_version={initial}");
            writer.Run("COMMIT");
            foreach (string suffix in new[]{"","-wal","-shm"}) {
                Require(new FileInfo(main+suffix).Length > 32, "Missing controlled WAL/SHM");
                File.Copy(main+suffix, Path.Combine(args[3], "fits.sqlite3"+suffix));
            }
            return;
        }
        Require(args[1] == "probe" && args.Length == 9, "Invalid ACL worker arguments");
        string root=args[2], fixture=args[3], reference=args[4], mode=args[5];
        bool empty=mode=="empty", windows=args[8]=="windows";
        Require(windows==OperatingSystem.IsWindows() && (!windows || Environment.Is64BitProcess), "Platform mismatch");
        using var manifest=JsonDocument.Parse(File.ReadAllText(Path.Combine(fixture,"samples.json")));
        var cases=manifest.RootElement.GetProperty("samples").Deserialize<Witness[]>(CaseOptions)!
            .GroupBy(w=>w.Fmt).Select(g=>Load(g.First(),fixture)).ToArray();
        Require(cases.Length>0,"Empty fixture");
        var donor=new FitStore(reference, Path.Combine(reference,"private-profile"));
        var values=cases.Select(c=>Read(donor,c)).ToArray();
        var profiles=new List<object>();
        foreach(string profile in args.Skip(6).Take(2)) {
            var store=new FitStore(root,profile);
            var reads=new List<string>(); var reasons=new List<string>();
            foreach(var c in cases) {
                try {
                    long epoch;
                    object? value=c.Sample.Fmt==5 ? store.ReadCurrent(c.Sample.Key,c.Expected.Length/24,c.Slot,out epoch,CancellationToken.None)
                                                 : store.ReadSheet(c.Sample.Key,c.Slot,null,out epoch,CancellationToken.None);
                    Require(epoch==0 && (value==null)==empty,"Unexpected miss, hit, or epoch");
                    if (value!=null) Verify(c,value);
                    reads.Add(value==null?"empty":"hit");
                } catch(Exception e) when(ReadOnlyStorageError(e)) {
                    Require(!empty,"Cold empty read unexpectedly faulted");
                    reads.Add("unavailable");reasons.Add(e.Message);
                }
            }
            Require(reads.Distinct().Count()==1,"Inconsistent read availability");
            string history;
            try {
                var all=store.ReadReceipts().ToDictionary(x=>x.Slot.Id);
                if(empty) Require(all.Count==0,"Empty install returned receipts");
                else foreach(var c in cases) Require(all.TryGetValue(c.Slot.Id,out var r) &&
                    r.Signature==c.Sample.Signature && r.Recent.SequenceEqual(c.Sample.History),"Read-only history changed");
                history=empty?"empty":"hit";
            } catch(Exception e) when(ReadOnlyStorageError(e)) {
                Require(!empty,"Cold empty history load unexpectedly faulted");
                history="unavailable";reasons.Add(e.Message);
            }
            Require(history==reads[0],"History and body disagreed on availability");
            // Probe an independent new slot so the existing valid-row shortcut cannot pass.
            var receipt=new FitReceipt(cases[0].Slot with {Context="PrivateAclProbe-"+Path.GetFileName(profile)},cases[0].Sample.Signature);
            bool saved=Publish(store,cases[0],receipt,values[0]);
            Require(!saved && store.Failures>0 && store.Commits==0,"Read-only publication succeeded or failed silently");
            profiles.Add(new {profile=Path.GetFileName(profile),reads,reasons,history,saved,failures=store.Failures,commits=store.Commits});
        }
        using var proc=Process.GetCurrentProcess();
        var lib=proc.Modules.Cast<ProcessModule>().First(m=>windows ? m.ModuleName.Equals("winsqlite3.dll",StringComparison.OrdinalIgnoreCase):
                m.ModuleName.StartsWith("libsqlite3.so",StringComparison.Ordinal));
        Require(!windows || string.Equals(Path.GetDirectoryName(lib.FileName),Environment.SystemDirectory,StringComparison.OrdinalIgnoreCase),"Not system winsqlite3");
        Console.WriteLine(JsonSerializer.Serialize(new {mode,native=lib.FileName,formats=cases.Select(c=>c.Sample.Fmt),profiles}));
    }

    static bool ReadOnlyStorageError(Exception e) =>
        e is UnauthorizedAccessException || (e is IOException && e is not EndOfStreamException &&
          (e.Message.Contains("readonly",StringComparison.OrdinalIgnoreCase) ||
           e.Message.Contains("unable to open",StringComparison.OrdinalIgnoreCase) ||
           e.Message.Contains("access",StringComparison.OrdinalIgnoreCase)));
}
