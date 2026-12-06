"""Pair a real automatic import with a visibility release or a specific diagnostic intervention."""
import argparse
import json
import os
from pathlib import Path
import shutil

import contour_migration
import foreground_tail
import identity
import migration_waits
import provider_ab


PAIRS = {
    "visible": ("normal", "after-visible"),
    "transaction": ("held-transaction", "coupled-owner"),
    "runnable": ("runnable-control", "runnable-pressure"),
    "collection": ("normal", "collect"),
    "priming": ("normal", "disposable-prime"),
}


def make_runner(args, seed, probe):
    dest = args.work / ("traced" if probe else "normal")
    original = Path(seed["runner"])
    if probe:
        migration_waits.instrument(args, original, dest)
    else:
        shutil.copytree(original.parents[3], dest, ignore=shutil.ignore_patterns("bin", "obj"))
    shutil.copy2(Path(__file__).with_name("ImportCausality.cs"), dest)
    def change(name, before, after):
        provider_ab.change(dest / name, before, after)
    change("FitStore.Writer.cs", "readonly object gate=new();",
           "internal object ValidationGate => gate;\n    readonly object gate=new();")
    change("FitStore.Legacy.cs", "await Task.Delay(16,active.Token).ConfigureAwait(false);",
           "await Task.Delay(16,active.Token).ConfigureAwait(false);\n"
           "                await global::FramePerf.WaitForForeground(active.Token).ConfigureAwait(false);")
    change("FitStore.Legacy.cs", 'using var archiveTime=new global::FramePerf.StudySlice("archive");',
           'using var causalLane=new global::FramePerf.ArchiveRole(background);\n'
           'using var archiveTime=new global::FramePerf.StudySlice("archive");')
    change("FitSqlite.cs", "internal void Run(string sql) {",
           "internal void Run(string sql) { global::FramePerf.BeforeNativeRun(sql);")
    change("FramePerf.cs", "start=Now();\n#if MAINTENANCE", "PrepareCausality(); start=Now();\n#if MAINTENANCE")
    change("FramePerf.cs", "double t=Now(); LightStart();", "double t=Now(); CausalUpdate(); LightStart();")
    change("FramePerf.cs", "static void SettleSheets(FitStore store,int period){",
           "static void SettleSheets(FitStore store,int period){ ReachedVisible();")
    change("OwnerLatency.cs", 'Environment.GetEnvironmentVariable("FIT_PRIME")=="1"',
           'Environment.GetEnvironmentVariable("FIT_PRIME")=="1" || causalMode=="disposable-prime"')
    change("OwnerLatency.cs", "firstStoreOps=firstOps,", "intervention=CausalReport(),firstStoreOps=firstOps,")
    identity.compile_project(args.dotnet, dest / "Runner.csproj")
    exe = next((dest / "bin/Release").glob("net*/Runner.dll"))
    return dict(seed, runner=str(exe), runnerSha=foreground_tail.hashfile(exe))


def longest_overlap(start, end, segments):
    return max((min(end, s[1]) - max(start, s[0]) for s in segments), default=0)


def check(row, mode):
    if not (row["expectedMix"] and row["exactReopen"] and row["archive"] == 256
            and row["rowHistories"] == 96 and not row["untrackedWrites"] and not row["q"]["Failed"]
            and not row["q"]["PendingCount"]):
        raise ValueError("Population, queue drain, history or first re-open verification failed")
    study = row["study"]
    causal = study["intervention"]
    if mode == "after-visible" and (row["actualOverlap"] or causal["importAdmitted"] < causal["visible"]):
        raise ValueError("Archive ran before the visibility release")
    if mode == "disposable-prime" and study["primeHits"] != 8:
        raise ValueError("The disposable JIT prelude failed to produce eight independent hits")
    if mode not in ("held-transaction", "coupled-owner", "collect", "runnable-pressure", "runnable-control"):
        return
    frames = study["frames"]
    if mode in ("held-transaction", "coupled-owner"):
        b, e = frames[0][:2]
        if not causal["holdBegin"] < b < causal["holdEnd"]:
            raise ValueError("Owner and the pending native COMMIT did not coincide")
        gate = [(w["b"], w["e"]) for w in study["waits"]["events"]
                if w["role"] == "owner" and w["site"] == "monitor.gate"]
        wait = longest_overlap(b, e, gate)
        if (wait > 70) != (mode == "coupled-owner"):
            raise ValueError("Actual queue monitor did not discriminate the deliberately blocked owner")
    elif mode == "collect" and frames[3][9] < 1:
        raise ValueError("Programmed generation-2 collection was not assigned to the targeted update")
    elif mode.startswith("runnable") and not frames[3][0] <= causal["interruptBegin"] < causal["interruptEnd"] <= frames[3][1]:
        raise ValueError("Controlled scheduling interval fell outside the target update")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("build", "seed", "work", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--pair", choices=PAIRS, default="visible")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--record-negative", action="store_true",
                        help="Keep per-key raw and decoded evidence if a timed control changes an incumbent")
    args = parser.parse_args()
    args.work = args.work.resolve()
    args.build = args.build.resolve()
    args.work.mkdir(exist_ok=True, parents=True)
    args.rows, args.vertices, args.period_ms, args.burst = 96, 256, 8, 4
    args.archive_rows, args.archive_vertices = 256, 1024
    manifest = args.work / "interventions.json"
    if args.prepare:
        seed = json.loads((args.seed / "proof.json").read_text())["candidate"]
        seed.setdefault("installRoot", str(args.seed.resolve() / "candidate/install"))
        binaries = {name: make_runner(args, seed, trace) for name, trace in (("normal", False), ("traced", True))}
        manifest.write_text(json.dumps(binaries))
        return
    is_trace = args.pair in ("transaction", "runnable", "collection")
    seed = json.loads(manifest.read_text())["traced" if is_trace else "normal"]
    if is_trace:
        os.environ["FIT_WAIT_PROBE"] = "1"
    rows = []
    pair = PAIRS[args.pair]
    for trial in range(1, args.repeats + 1):
        for order, arms in (("AB", pair), ("BA", reversed(pair))):
            for arm in arms:
                os.environ["FIT_IMPORT_INTERVENTION"] = arm
                result = contour_migration.measured(args, arm, seed, record_history_changes=args.record_negative)
                result.update(order=order, trial=trial)
                rows.append(result)
                args.output.write_text(json.dumps(dict(
                    pair=args.pair, probe=is_trace, inputSHA=seed["seedSha"], runnerSHA=seed["runnerSha"],
                    cases=rows), separators=(",", ":")))
                if args.record_negative:
                    try:
                        check(result, arm)
                    except ValueError as error:
                        result["failedGate"]=str(error)
                    if result["changedIncumbentHistories"]:
                        result["historyGateFailed"]=True
                    args.output.write_text(json.dumps(dict(
                        pair=args.pair, probe=is_trace, inputSHA=seed["seedSha"], runnerSHA=seed["runnerSha"],
                        cases=rows), separators=(",", ":")))
                else:
                    check(result, arm)
                print(trial, order, arm, flush=True)


if __name__ == "__main__":
    main()
