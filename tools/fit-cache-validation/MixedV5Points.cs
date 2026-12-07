// Diagnostic markers are inserted only in temporary validation copies of ReadSnapshot.
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;
using SharedFigureRuntime.Contracts;

internal static class MixedV5Points {
    record Sample(string Slot, string Key, int Format, string Payload, string? Basis);
    static readonly string[] Stages = {"address","openOrRent","prepareBind","sqliteStep","metadataBytes",
        "rowAuth","payloadBytes","basisBytes","release","payloadHash","basisHash","return"};
    static readonly string[] Counters = {"WallTicks","CpuNs","RunnableNs","BlockReadBytes","PreadCalls",
        "PreadBytes","PreadNs","JitTicks","GcTicks"};
    const int ControlIndex = 7;
    static int active = -1, next;
    static string mode = "", control = "";
    static MixedIoMeter[] meters = Array.Empty<MixedIoMeter>();
    static long[] clocks = Array.Empty<long>();

    public static void Mark(int stage) {
        if (active < 0) return;
        if (active == ControlIndex && control == "rowAuth-drop" && stage < Stages.Length && Stages[stage] == "rowAuth") return;
        if (stage != next)
            throw new InvalidDataException($"Missing stage {Stages[next]} at index {active}");
        next++;
        int index = active * (Stages.Length + 1) + stage;
        if (mode == "diagnostic") meters[index] = MixedIoMeter.Now();
        else clocks[index] = Stopwatch.GetTimestamp();
        if (stage == Stages.Length || active != ControlIndex || control == "none") return;
        string target = Stages[stage];
        if (control == "sqliteStep-sleep" && target == "sqliteStep") Thread.Sleep(35);
        if ((control == "rowAuth-cpu" && target == "rowAuth") ||
            (control == "payloadHash-cpu" && target == "payloadHash")) {
            long until = MixedIoMeter.ThreadCpuNs() + 25_000_000;
            while (MixedIoMeter.ThreadCpuNs() < until) Thread.SpinWait(32);
        }
    }

    sealed class Run(int count, string capture) {
        public readonly long[] Ticks = new long[count];
        public readonly long[] Clocks = capture == "clock" ? new long[count*(Stages.Length+1)] : Array.Empty<long>();
        public readonly MixedIoMeter[] Meters = capture == "diagnostic" ? new MixedIoMeter[count*(Stages.Length+1)] : Array.Empty<MixedIoMeter>();
        public double TotalMs, ProcessCpuMs;
        public long PeakRss, AllocatedBytes;
    }

    static void Pass(FitCacheDatabaseV2 db, Sample[] rows, string intervention, Run run) {
        bool traced = mode != "normal";
        clocks = run.Clocks;
        meters = run.Meters;
        using var process = Process.GetCurrentProcess();
        var cpu = process.TotalProcessorTime;
        long allocated = GC.GetTotalAllocatedBytes(true);
        long start = Stopwatch.GetTimestamp();
        control = intervention;
        for (int i = 0; i < rows.Length; i++) {
            var row = rows[i];
            if (traced) { active = i; next = 0; Mark(0); }
            long t = Stopwatch.GetTimestamp();
            var bytes = db.ReadCurrentOnWorker(row.Slot,row.Key,row.Format,out var epoch,out var basis,CancellationToken.None);
            run.Ticks[i] = Stopwatch.GetTimestamp() - t;
            if (traced) {
                if (next != Stages.Length) throw new InvalidDataException($"Missing stage {Stages[next]} at index {i}");
                Mark(Stages.Length);
                active = -1;
            }
            if (epoch != 0 || bytes == null || !Convert.ToHexString(SHA256.HashData(bytes)).Equals(row.Payload,StringComparison.OrdinalIgnoreCase)
                || !string.Equals(basis == null ? null : Convert.ToHexString(SHA256.HashData(basis)),row.Basis,StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException($"Independent decoded packet check failed for slot {row.Slot} at {i}");
        }
        run.TotalMs = Stopwatch.GetElapsedTime(start).TotalMilliseconds;
        process.Refresh();
        run.AllocatedBytes = GC.GetTotalAllocatedBytes(true) - allocated;
        run.ProcessCpuMs = (process.TotalProcessorTime - cpu).TotalMilliseconds;
        run.PeakRss = process.PeakWorkingSet64;
    }

    static object Output(Run run) {
        // Materialize both reports after both passes to keep reporting allocations outside the warm pass.
        int stride = Stages.Length + 1;
        var parts = new long[mode != "normal" ? run.Ticks.Length : 0][][];
        for (int i = 0; i < parts.Length; i++) {
            parts[i] = new long[Stages.Length][];
            for (int j = 0; j < Stages.Length; j++) {
                int k = i * stride + j;
                if (mode == "clock") parts[i][j] = new[]{run.Clocks[k+1]-run.Clocks[k]};
                else {
                    var d = run.Meters[k+1].Minus(run.Meters[k]);
                    parts[i][j] = new[]{d.WallTicks,d.CpuNs,d.RunnableNs,d.BlockReadBytes,d.PreadCalls,
                        d.PreadBytes,d.PreadNs,d.JitTicks,d.GcTicks};
                }
            }
        }
        return new {ticks=run.Ticks,parts,totalMs=run.TotalMs,processCpuMs=run.ProcessCpuMs,peakRss=run.PeakRss,allocatedBytes=run.AllocatedBytes};
    }

    static void Main(string[] args) {
        var rows = JsonSerializer.Deserialize<Sample[]>(File.ReadAllText(args[1]))!;
        mode = args[2];
        if (mode != "normal" && mode != "clock" && mode != "diagnostic") throw new ArgumentException("Unknown mode");
        if (args[3] != "none" && mode != "diagnostic") throw new ArgumentException("Fault probes need diagnostic mode");
        if (mode == "diagnostic") _ = MixedIoMeter.Now();
        var db = new FitCacheDatabaseV2(args[0]);
        var first = new Run(rows.Length,mode);
        var warm = new Run(rows.Length,mode);
        Pass(db,rows,args[3],first);
        Pass(db,rows,"none",warm);
        var floors = new long[mode == "normal" ? 0 : 1024];
        for (int i = 0; i < floors.Length; i++) {
            if (mode == "clock") {
                long t = Stopwatch.GetTimestamp();
                floors[i] = Stopwatch.GetTimestamp() - t;
            } else {
                var t = MixedIoMeter.Now();
                floors[i] = MixedIoMeter.Now().Minus(t).WallTicks;
            }
        }
        var report = new {tickFrequency=Stopwatch.Frequency,stages=Stages,
            counters=mode=="clock" ? new[]{"WallTicks"} : Counters,first=Output(first),warm=Output(warm),consecutiveMarkerTicks=floors};
        File.WriteAllText(args[4],JsonSerializer.Serialize(report));
    }
}
