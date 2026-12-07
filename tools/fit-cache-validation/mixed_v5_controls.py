"""Falsify the method, inode and runnable-wait counters on a small paired V5 store."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from template_points import residency


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@contextmanager
def competitors(cpu, count):
    # The pipes establish that every competing worker reached the selected CPU.
    children = []
    script = "import os,sys; os.sched_setaffinity(0,{int(sys.argv[1])}); " \
             "print('pinned',flush=True)\nwhile True: pass"
    try:
        for _ in range(count):
            child = subprocess.Popen([sys.executable, "-c", script, str(cpu)], stdout=subprocess.PIPE)
            children.append(child)
            if child.stdout.readline() != b"pinned\n":
                raise RuntimeError("CPU competitor did not acknowledge affinity")
        yield
    finally:
        for child in children:
            child.terminate()
        for child in children:
            child.wait(10)
            child.stdout.close()


def segment(row, stage):
    part = row["first"]["parts"][7][row["stages"].index(stage)]
    return dict(zip(row["counters"], part, strict=True))


def totals(row, pass_name):
    sums = [0] * len(row["counters"])
    for point in row[pass_name]["parts"]:
        for part in point:
            for i, value in enumerate(part):
                sums[i] += value
    return dict(zip(row["counters"], sums, strict=True))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("build", "database", "pairs", "output"):
        p.add_argument("--" + name, required=True, type=Path)
    p.add_argument("--dotnet", default="dotnet")
    args = p.parse_args()
    db = args.database.resolve()
    binaries = args.build.resolve()
    dll, = (binaries / "diagnostic/bin/Release").glob("net*/Runner.dll")
    shim = binaries / "libfitfilecalls.so"
    pairs = json.loads(args.pairs.read_text())
    if len(pairs) < 4:
        p.error("The stage fault is injected at read 8; supply at least four pairs")
    indices = random.Random(20261207).sample(range(len(pairs)), min(12, len(pairs)))
    cpu = min(os.sched_getaffinity(0))
    delay_file = Path("/proc/sys/kernel/task_delayacct")
    proof = dict(database=digest(db), pairs=digest(args.pairs), diagnosticAssembly=digest(dll),
                 shim=digest(shim), selectedPairs=indices, cpu=cpu,
                 kernelDelayAccounting=delay_file.read_text().strip() if delay_file.exists() else None,
                 runs=[])
    args.output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="mixed-controls-") as temp:
        work = Path(temp)
        decoy = work / "other"
        decoy.touch()
        if decoy.samefile(db):
            raise ValueError("Need a separate inode")
        for reverse in (False, True):
            order = "reverse" if reverse else "forward"
            sequence = []
            labels = []
            for position, idx in enumerate(indices):
                arms = ("inline", "template")
                if bool(position % 2) != reverse:
                    arms = arms[::-1]
                for arm in arms:
                    sequence.append(pairs[idx][arm])
                    labels.append(arm)
            sample = work / "sequence.json"
            sample.write_text(json.dumps(sequence))
            arms = [
                ("target", "none", db, 0), ("wrong-inode", "none", decoy, 0),
                ("park", "sqliteStep-sleep", db, 0), ("hash-cpu", "payloadHash-cpu", db, 0),
                ("auth-cpu", "rowAuth-cpu", db, 0), ("auth-contention", "rowAuth-cpu", db, 2),
                ("drop-site", "rowAuth-drop", db, 0),
            ]
            if reverse:
                arms.reverse()
            observations = {}
            for label, injection, watch, busy in arms:
                result = work / (label + ".json")
                result.unlink(missing_ok=True)
                cmd = ["taskset", "-c", str(cpu), args.dotnet, str(dll), str(db.parent),
                       str(sample), "diagnostic", injection, str(result)]
                env = dict(os.environ, LD_PRELOAD=str(shim), LD_LIBRARY_PATH=str(binaries),
                           FIT_FILE_CALLS_TARGET=str(watch))
                with db.open("rb") as file:
                    os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                    before = residency(file)
                    with competitors(cpu, busy):
                        process = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
                    after = residency(file)
                item = dict(order=order, label=label, control=injection, competitors=busy,
                            sequenceSha256=digest(sample), labels=labels, probeIndex=7,
                            inode="database" if watch == db else "decoy",
                            pagesBefore=before, pagesAfter=after, returncode=process.returncode)
                if label == "drop-site":
                    if process.returncode == 0 or "Missing stage rowAuth at index 7" not in process.stderr:
                        raise AssertionError("Missing phase escaped detection: " + process.stderr[-1200:])
                    item["expectedRejection"] = "Missing stage rowAuth at index 7"
                else:
                    if process.returncode:
                        raise RuntimeError(process.stderr[-1500:])
                    row = json.loads(result.read_text())
                    if not all(len(row[name]["parts"]) == len(sequence) for name in ("first", "warm")):
                        raise AssertionError("Incomplete diagnostic passes")
                    measured = {name: totals(row, name) for name in ("first", "warm")}
                    if watch == db:
                        if measured["first"]["PreadCalls"] <= 0 or measured["first"]["PreadBytes"] <= 0:
                            raise AssertionError("Native database reads missing")
                    elif measured["first"]["PreadCalls"] or measured["warm"]["PreadCalls"]:
                        raise AssertionError("Wrong inode registered a read")
                    stage = {"park": "sqliteStep", "hash-cpu": "payloadHash",
                             "auth-cpu": "rowAuth", "auth-contention": "rowAuth"}.get(label)
                    if stage:
                        metrics = segment(row, stage)
                        wall_ms = 1000 * metrics["WallTicks"] / row["tickFrequency"]
                        cpu_ms = metrics["CpuNs"] / 1e6
                        if label == "park":
                            if wall_ms < 32 or cpu_ms > 10:
                                raise AssertionError("Park outside expected step or charged as CPU")
                        elif min(wall_ms, cpu_ms) < 23:
                            raise AssertionError("Thread CPU pulse missed in " + stage)
                        item["inducedSegment"] = dict(stage=stage, wallMs=wall_ms, **metrics)
                        observations[label] = metrics
                    item.update(stageNames=row["stages"], counterNames=row["counters"],
                                frequency=row["tickFrequency"], totals=measured,
                                firstParts=row["first"]["parts"], warmParts=row["warm"]["parts"])
                proof["runs"].append(item)
                print(order, label, item.get("expectedRejection") or item.get("inducedSegment",{}).get("wallMs"),
                      flush=True)
                args.output.write_text(json.dumps(proof, separators=(",",":")) + "\n")
            alone, pressured = observations["auth-cpu"], observations["auth-contention"]
            if pressured["RunnableNs"] < max(12_000_000, alone["RunnableNs"] + 8_000_000):
                raise AssertionError("Two pinned competitors did not produce distinguishable runnable wait")
    if digest(db) != proof["database"]:
        raise AssertionError("Control modified the database")
    proof["passed"] = True
    args.output.write_text(json.dumps(proof, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
