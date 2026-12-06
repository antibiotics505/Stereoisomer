"""Compile and drive the three real menu/update implementations with public storage code."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from run import BASE_CORE, BASE_CALLER, PREV_CORE, PREV_CALLER, build, git_text, roots

HERE = Path(__file__).resolve().parent


def runner(args, tmp, version):
    baseline, previous = version == "uat", version == "previous"
    dll = build(args, tmp, baseline, previous=previous)
    src = dll.parents[3]
    ref = BASE_CALLER if baseline else PREV_CALLER
    path = "Source/ClothingWarmMenu59.cs"
    source = git_text(args.caller, ref, path) if baseline or previous else (args.caller / path).read_text()
    (src / "ClothingWarmMenu59.cs").write_text(source)
    inputs = sorted(set(src.glob("Fit*.cs")) | {src / "ClothingWarmMenu59.cs"})
    fingerprint = hashlib.sha256()
    for file in inputs:
        fingerprint.update(file.name.encode() + b"\x00")
        fingerprint.update(hashlib.sha256(file.read_bytes()).digest())
    shutil.copy2(HERE / "MenuChecks.cs", src)
    cfg = src / "Runner.csproj"
    cfg.write_text(cfg.read_text().replace("<StartupObject>Program<", "<StartupObject>MenuChecks<"))
    # Observe actual completion only after the original publication/commit returns.
    store = src / "FitStore.cs"
    code = store.read_text()
    mark = "Interlocked.Increment(ref Commits);" if "Interlocked.Increment(ref Commits);" in code else "Commits++;"
    code, n = re.subn("(?<![A-Za-z])" + re.escape(mark), mark + " global::MenuChecks.Published(key);", code)
    if n != 1:
        raise RuntimeError("Cannot uniquely locate successful payload commit")
    if not baseline and not previous:
        clear = "internal int Clear(CancellationToken token){"
        if code.count(clear) != 1:
            raise RuntimeError("Cannot locate clear-worker observation point")
        code = code.replace(clear, clear+"global::MenuChecks.EnterClear();")
    store.write_text(code)
    proc = subprocess.run([args.dotnet, "build", "-c", "Release", cfg, "--no-restore", "-v", "quiet"],
                          capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(proc.stdout + proc.stderr)
    return dll, fingerprint.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--core", type=Path, default=HERE.parents[1])
    ap.add_argument("--caller", type=Path, required=True)
    ap.add_argument("--dotnet", default="dotnet")
    ap.add_argument("--outfits", type=int, default=8, choices=range(2, 9))
    ap.add_argument("--vertices", type=int, default=768)
    ap.add_argument("--period-ms", type=float, default=4)
    ap.add_argument("--hold-ms", type=int, default=160)
    ap.add_argument("--output", type=Path)
    a = ap.parse_args()
    if a.vertices < 3 or not 0 < a.period_ms <= 16 or not 50 <= a.hold_ms <= 1000:
        ap.error("invalid workload")
    config = dict(outfits=a.outfits, layers=3, vertices=a.vertices, periodMs=a.period_ms, holdMs=a.hold_ms)
    results, fingerprints, exes = {}, {}, {}
    history_upgrades = {}
    def execute(version, case, where):
        proc = subprocess.run([str(s) for s in (a.dotnet, exes[version], case, *where, a.outfits,
                                a.vertices, a.period_ms, a.hold_ms)], text=True, capture_output=True, timeout=45)
        if proc.returncode:
            raise RuntimeError(f"{version}/{case}: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout.strip().splitlines()[-1])

    with tempfile.TemporaryDirectory(prefix="real-fit-menu-") as d:
        tmp = Path(d)
        for version in ["uat", "previous", "candidate"]:
            exes[version], fingerprints[version] = runner(a, tmp, version)
            results[version] = {}
            regular = roots(tmp, version + "-regular")
            for case in ["cold", "warm", "partial", "publication", "cancel", "clear", "load", "history"]:
                where = regular if case in ("warm", "cold", "history") else roots(tmp, version + "-" + case)
                results[version][case] = execute(version, case, where)
        legacy_menu = roots(tmp, "migration-lifecycle")
        execute("uat", "cold", legacy_menu)
        results["candidate"]["migration-lifecycle"] = execute("candidate", "migration-lifecycle", legacy_menu)
        results["candidate"]["receipt-churn"] = execute("candidate", "receipt-churn", roots(tmp,"receipt-churn"))
        results["candidate"]["clear-live"] = execute("candidate","clear-live",roots(tmp,"clear-live"))
        for source, case in [("uat", "v1-history"), ("previous", "schema-history")]:
            where = roots(tmp, case)
            execute(source, "cold", where)
            history_upgrades[source] = execute("candidate", case, where)
    report = dict(workload=config, revisions=dict(uat=[BASE_CORE, BASE_CALLER], previous=[PREV_CORE, PREV_CALLER],
                  candidate=[subprocess.check_output(["git","-C",a.core,"rev-parse","HEAD"],text=True).strip(),
                             subprocess.check_output(["git","-C",a.caller,"rev-parse","HEAD"],text=True).strip()]),
                  sourceFingerprint=fingerprints, candidateSource="working tree, includes uncommitted changes if present",
                  timing="Milliseconds. Owner includes Tick, BookStatus and synthetic dependent-plan validation. "
                         "Ready is the actual handoff to the next plan step. Durable timestamps follow new commits. "
                         "Pre-existing disk hits need no new commit. No real renderer is present.",
                  historyUpgrades=history_upgrades, results=results)
    data = json.dumps(report, indent=2)
    if a.output:
        a.output.write_text(data+"\n")
    print(data)


if __name__ == "__main__":
    main()
