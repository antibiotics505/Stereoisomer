// This file is compiled into the managed validation driver only.
using System.Runtime.InteropServices;
using RatkinFacePlaybackTest.ClothingCache;

internal static partial class FramePerf {
    static readonly string? causalMode = Environment.GetEnvironmentVariable("FIT_IMPORT_INTERVENTION");
    static readonly TaskCompletionSource<bool> visibleReady = new(TaskCreationOptions.RunContinuationsAsynchronously);
    static readonly ManualResetEventSlim archiveParked = new(), firstUpdate = new(), pressureOn = new();
    [ThreadStatic] static bool archived;
    static int firstCommit;
    static double holdBegin, holdEnd, updateBegin, effectStart, effectEnd, visibleAt, importAdmitted;
    static readonly List<Thread> contenders = new();
    static volatile bool stopContention;
    static byte[]? originalMask, pressureMask;
    [DllImport("libc")] static extern int sched_setaffinity(int pid, nuint size, byte[] mask);
    [DllImport("libc")] static extern int sched_getaffinity(int pid, nuint size, byte[] mask);
    static bool HoldCommit => causalMode is "held-transaction" or "coupled-owner";

    internal readonly struct ArchiveRole : IDisposable {
        readonly bool prior;
        internal ArchiveRole(bool activity) { prior = archived; archived = activity; }
        public void Dispose() => archived = prior;
    }

    internal static async Task WaitForForeground(CancellationToken token) {
        if (!measureStudy) return;
        if (causalMode == "after-visible") await visibleReady.Task.WaitAsync(token).ConfigureAwait(false);
        importAdmitted = Now();
    }
    internal static void BeforeNativeRun(string sql) {
        if (!measureStudy || !archived || !HoldCommit || sql != "COMMIT"
            || Interlocked.CompareExchange(ref firstCommit, 1, 0) != 0) return;
        void Hold() {
            holdBegin = Now();
            archiveParked.Set();
            if (!firstUpdate.Wait(10000)) throw new TimeoutException("Foreground never entered its first real update");
            Thread.Sleep(110);
            holdEnd = Now();
        }
        if (causalMode == "coupled-owner") {
            lock (lightStore!.Writer.ValidationGate) Hold();
        } else Hold();
    }
    static void PrepareCausality() {
        if (!measureStudy) return;
        if (HoldCommit) {
            // Outside the measured frame, for both controls: start the real import and
            // place its first transaction behind the same physical COMMIT boundary.
            _ = lightStore!.StartMigration();
            if (!archiveParked.Wait(10000)) throw new TimeoutException("Importer failed to enter COMMIT");
        }
        if (causalMode is not ("runnable-control" or "runnable-pressure")) return;
        originalMask = new byte[128];
        if (sched_getaffinity(0, (nuint)originalMask.Length, originalMask) != 0) throw new IOException("sched_getaffinity");
        var single = new byte[originalMask.Length];
        int index = Array.FindIndex(originalMask, x => x != 0);
        single[index] = (byte)(originalMask[index] & -originalMask[index]);
        pressureMask = single;
        for (int i = 0; i < 3; i++) {
            var thread = new Thread(() => {
                if (sched_setaffinity(0, (nuint)single.Length, single) != 0) throw new IOException("Pin contender");
                pressureOn.Wait();
                if (causalMode == "runnable-pressure") while (!stopContention) Thread.SpinWait(150);
            }) { IsBackground = true };
            thread.Start();
            contenders.Add(thread);
        }
    }
    static void CausalUpdate() {
        if (!measureStudy) return;
        if (frame == 0 && HoldCommit) {
            updateBegin = Now();
            firstUpdate.Set();
            // Same production queue call in the held-transaction and deliberately
            // coupled controls; the latter has the real admission lock across COMMIT.
            _ = lightStore!.Writer.Snapshot();
        }
        if (frame != 3) return;
        if (causalMode == "collect") {
            effectStart = Now();
            GC.Collect(2, GCCollectionMode.Forced, blocking: true, compacting: true);
            effectEnd = Now();
        }
        if (originalMask == null) return;
        if (sched_setaffinity(0, (nuint)pressureMask!.Length, pressureMask) != 0) throw new IOException("Pin owner");
        effectStart = Now();
        pressureOn.Set();
        double until = StudyCpu() + 12;
        while (StudyCpu() < until) Thread.SpinWait(150);
        effectEnd = Now();
        stopContention = true;
        if (sched_setaffinity(0, (nuint)originalMask.Length, originalMask) != 0) throw new IOException("Restore affinity");
    }
    static void ReachedVisible() {
        if (!measureStudy || visibleReady.Task.IsCompleted) return;
        visibleAt = Now();
        visibleReady.TrySetResult(true);
    }
    static object CausalReport() {
        double? Since(double t) => t == 0 ? null : t - start;
        return new { mode = causalMode ?? "normal", holdBegin = Since(holdBegin), holdEnd = Since(holdEnd),
            firstOwner = Since(updateBegin), interruptBegin = Since(effectStart), interruptEnd = Since(effectEnd),
            visible = Since(visibleAt), importAdmitted = Since(importAdmitted), archiveDone = Since(lightDone),
            ownerStages = samples.Where(s => s.Owner && s.Ms >= .20)
                .Select(s => new { stage = s.Name, b = s.Start - start, e = s.Start + s.Ms - start }).ToArray() };
    }
}
