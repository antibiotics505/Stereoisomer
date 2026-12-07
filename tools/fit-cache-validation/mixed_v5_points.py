"""Measure authenticated inline and template point reads interleaved within one small stopped V5 store."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import random
import shutil
import sqlite3
import subprocess
from installed_verify import stopped_state
from point_read_tail import digest
from run import build
from template_points import residency

HERE = Path(__file__).resolve().parent
MARKERS = (
    (1, "var db = worker.HasValue ? TakeWorkerReader"),
    (2, "using (var row = db.PrepareProbe(Probe(db.Schema)))"),
    (3, 'if (!row.Next()) throw new IOException("Unknown fit database generation or schema");'),
    (4, "epoch = row.Int(11);"),
    (5, "if (Same(entry.Key,keyBytes) && entry.Verified(epoch))"),
    (6, "payload = row.Blob(12);"),
    (7, "if (entry.BasisId != 0) source = row.Blob(13);"),
    (8, "                    }\n                }\n            }\n            ReturnReader(db);"),
    (9, "if (payload == null || !Same(SHA256.HashData(payload),entry!.PayloadHash))"),
    (10, "if (entry.BasisId != 0 && (source == null"),
    (11, "basis = source;"),
)


def binary(root, kind):
    return next((root / kind / "bin/Release").glob("net*/Runner.dll"))


def prepare(a):
    scratch = a.work / "scaffold"
    scratch.mkdir()
    a.source_hashes = {}
    base = build(a, scratch).parents[3]
    for kind in ("normal", "diagnostic"):
        project = a.work / kind
        shutil.copytree(base, project, ignore=shutil.ignore_patterns("bin", "obj"))
        for name in ("MixedV5Points.cs", "MixedIoMeter.cs", "FileCallMeter.cs"):
            shutil.copy2(HERE / name, project)
        cfg = project / "Runner.csproj"
        cfg.write_text(cfg.read_text().replace(">Program</StartupObject>", ">MixedV5Points</StartupObject>"))
        if kind == "diagnostic":
            src = project / "FitCacheDatabaseV2.cs"
            body = src.read_text()
            start = body.index("    byte[]? ReadSnapshot(")
            stop = body.index("    FitSqlite? TakeWorkerReader(", start)
            method = body[start:stop]
            for stage, marker in MARKERS:
                if method.count(marker) != 1:
                    raise ValueError(f"Ambiguous production stage {stage}: {marker}")
                method = method.replace(marker, f"global::MixedV5Points.Mark({stage});\n" + marker)
            src.write_text(body[:start] + method + body[stop:])
        subprocess.run([a.dotnet, "build", cfg, "-c", "Release", "-v", "quiet",
                        "-p:UseSharedCompilation=false"], check=True)
    shim = a.work / "libfitfilecalls.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-O2", "-o",
                    shim, HERE / "PointFileCalls.c", "-ldl"], check=True)
    proof = dict(production=a.source_hashes, binaries={kind: digest(binary(a.work, kind))
                    for kind in ("normal", "diagnostic")}, shim=digest(shim),
                 sdk=subprocess.check_output([a.dotnet, "--version"], text=True).strip())
    (a.work / "compiled.json").write_text(json.dumps(proof, indent=2))


def verify_pairs(db_path, pairs):
    seen = set()
    with closing(sqlite3.connect(db_path.as_uri()+"?immutable=1", uri=True)) as db:
        if db.execute("PRAGMA user_version").fetchone() != (5,):
            raise ValueError("Pairs must use the same V5 store")
        for pair in pairs:
            objects = []
            for kind, storage in (("inline","blob"), ("template","integer")):
                row = pair[kind]
                address = b'\x01'+bytes.fromhex(row["Slot"])
                result = db.execute("""SELECT typeof(f.k),CASE WHEN t.id IS NULL THEN f.k ELSE t.k END,
                       f.fmt,f.p,f.b,f.h,p.hash,b.hash
                       FROM fits f LEFT JOIN fit_templates t ON typeof(f.k)='integer' AND t.id=f.k
                       JOIN objects p ON p.id=f.p LEFT JOIN objects b ON b.id=f.b WHERE f.addr=?""",
                                    (address,)).fetchone()
                if result is None or result[:3] != (storage, bytes.fromhex(row["Key"]), row["Format"]):
                    raise ValueError("Inline/template, address, format or key mismatch")
                if result[6:] != (bytes.fromhex(row["Payload"]), bytes.fromhex(row["Basis"]) if row["Basis"] else None):
                    raise ValueError("Oracle object digest mismatch")
                if address in seen:
                    raise ValueError("Duplicate measured address")
                seen.add(address)
                objects.append(result[2:6])
            if objects[0] != objects[1]:
                raise ValueError("Pair differs in format, payload, basis or history")


def schedule(n, trial, invert):
    indices = list(range(n))
    random.Random(0xA177 + trial).shuffle(indices)
    seq = []
    for i, pair_id in enumerate(indices):
        kinds = ("inline", "template") if i % 2 == int(invert) else ("template", "inline")
        seq.extend((pair_id, kind) for kind in kinds)
    return seq


def run(a):
    proof = json.loads((a.work / "compiled.json").read_text())
    kind = "normal" if a.mode == "normal" else "diagnostic"
    exe = binary(a.work, kind)
    shim = a.work / "libfitfilecalls.so"
    if digest(exe) != proof["binaries"][kind] or digest(shim) != proof["shim"]:
        raise ValueError("Unrecognized measurement binary")
    path = a.db.resolve()
    before = stopped_state(path)[0]
    pairs = json.loads(a.pairs.read_text())
    if len(pairs) < 2:
        raise ValueError("At least two independent pairs required")
    verify_pairs(path, pairs)
    result = dict(mode=a.mode, proof=proof, pairsSha=digest(a.pairs), fileSha=digest(path), runs=[])
    env = dict(os.environ)
    if kind == "diagnostic" and a.mode == "diagnostic":
        env.update(LD_PRELOAD=str(shim), LD_LIBRARY_PATH=str(a.work), FIT_FILE_CALLS_TARGET=str(path))
    for t in range(a.trials):
        # Reverse process launch order as well as within-pair order over successive trials.
        for inv in ((False, True) if t % 2 == 0 else (True, False)):
            seq = schedule(len(pairs), t, inv)
            seq_path = a.work / "sequence.json"
            seq_path.write_text(json.dumps([pairs[i][k] for i,k in seq]))
            raw = a.work / "last.json"
            with path.open("rb") as file:
                os.fsync(file.fileno())  # Flush fixture construction before asking to evict its clean pages.
                os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                cold = residency(file)
                if cold["resident"]:
                    raise RuntimeError(f"Target still has {cold['resident']} resident pages before launch")
                subprocess.run([a.dotnet, exe, path.parent, seq_path, a.mode, "none", raw], env=env, check=True)
                after = residency(file)
            if before != stopped_state(path)[0]:
                raise ValueError("Main database changed during point measurement")
            data = json.loads(raw.read_text())
            data.update(trial=t+1, order="BA" if inv else "AB", sequence=seq,
                        residentBefore=cold, residentAfter=after)
            result["runs"].append(data)
            print(a.mode,t+1,data["order"],"initial resident pages",cold["resident"],flush=True)
    a.output.write_text(json.dumps(result, separators=(",", ":"))+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for n in ("core", "caller", "work"):
        parser.add_argument("--"+n, type=Path, required=True)
    for n in ("db", "pairs", "output"):
        parser.add_argument("--"+n, type=Path)
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--mode", choices=["normal","clock","diagnostic"], default="normal")
    parser.add_argument("--trials", type=int, default=3)
    a = parser.parse_args()
    a.work = a.work.resolve()
    a.work.mkdir(exist_ok=True, parents=True)
    if a.prepare:
        prepare(a)
    elif a.db and a.pairs and a.output and a.trials > 0:
        run(a)
    else:
        parser.error("A measurement needs --db, --pairs, --output, and a positive --trials")


if __name__ == "__main__":
    main()
