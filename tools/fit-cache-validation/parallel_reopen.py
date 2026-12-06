#!/usr/bin/env python3
"""Exercise worker SQLite connection startup on independent, closed copies of one synthetic sheet cache."""
import argparse
import copy
import hashlib
import json
from contextlib import closing, nullcontext
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile

import frames
import run


def edit(path, old, new):
    body = path.read_text()
    if body.count(old) != 1:
        raise ValueError(f"Diagnostic source moved: {path.name} / {old}")
    path.write_text(body.replace(old, new))


def build_checked(args, root, bypass):
    stage = root / ("uncoordinated" if bypass else "candidate")
    core = stage / "core" / "SharedCore/Source"
    caller = stage / "caller" / "Source"
    shutil.copytree(args.core / "SharedCore/Source", core)
    shutil.copytree(args.caller / "Source", caller)
    if bypass:
        edit(core / "FitCacheDatabaseV2.cs",
             "var db = worker.HasValue ? TakeWorkerReader(worker.Value) : TakeReader();",
             "var db = TakeReader();")
    # Inspect sqlite3_extended_errcode only after a failing prepare or step.
    # The production timeout and all successful SQLite operations stay intact.
    binding = core / "FitSqlite.cs"
    edit(binding, "IntPtr db, probe;", "IntPtr db, probe;\n    string? currentSql;")
    edit(binding, "this.owner = owner;", "this.owner = owner;\n            owner.currentSql = sql;")
    edit(binding, "readonly PointerFn Close, Step,", "readonly PointerFn Extended, Close, Step,")
    edit(binding, 'Close = Get<PointerFn>("close_v2");',
         'Close = Get<PointerFn>("close_v2");\n            Extended = Get<PointerFn>("extended_errcode");')
    edit(binding, "throw new Contracts.FitCacheBusyException(detail);",
         '{ Console.Error.WriteLine($"fit-busy {status} {api.Extended(db)} {currentSql}"); '
         'throw new Contracts.FitCacheBusyException(detail); }')
    opt = copy.copy(args)
    opt.core, opt.caller = stage / "core", stage / "caller"
    return run.build(opt, stage, frames=True)


def measure(args, exe, directory, mode, held_writer=False):
    where = (directory / "install", directory / "saves")
    db, = where[0].rglob("*.sqlite3")
    prestate = {file.name: file.stat().st_size for file in db.parent.glob(db.name + "*")}
    if set(prestate) != {db.name}:
        raise ValueError(f"Fixture retained a WAL or journal before reopen: {prestate}")
    holder = closing(sqlite3.connect(db)) if held_writer else nullcontext()
    with holder as writer:
        if writer:
            writer.execute("BEGIN IMMEDIATE")
        completed = subprocess.run(frames.argv(args, exe, mode, where), capture_output=True,
                                   text=True, timeout=30, check=True)
        if writer and not writer.in_transaction:
            raise RuntimeError("Peer writer was released early")
    report = json.loads(completed.stdout.splitlines()[-1])
    errors = [line.split(" ", 3)[1:] for line in completed.stderr.splitlines() if line.startswith("fit-busy ")]
    with closing(sqlite3.connect(db)) as connection:
        rows = connection.execute("SELECT count(*) FROM fits").fetchone()[0]
    if rows != args.rows or report["count"] != args.rows:
        raise RuntimeError(f"Lost durable fits or presented meshes: {rows}/{report['count']}")
    return dict(mode=mode, heldWriter=held_writer, prestate=prestate, rows=rows,
                hits=report["diskHits"], solves=report["solved"], digest=report["digest"],
                firstReadyMs=report["firstReadyMs"], sqliteErrors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", required=True, type=Path)
    parser.add_argument("--caller", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--repeats", type=int, default=16)
    parser.set_defaults(rows=96, vertices=256, period_ms=4, burst=8)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Use at least one independent parallel reopen")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    paths = [args.core / "SharedCore/Source" / name for name in ["FitCacheDatabaseV2.cs", "FitSqlite.cs"]]
    paths.extend(args.caller / "Source" / name for name in ["FitStore.cs", "FitWork59.cs", "SheetFitWork59.cs"])
    data = dict(sourceSha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
                rows=args.rows, vertices=args.vertices, periodMs=args.period_ms, burst=args.burst,
                variants={})
    digest = None
    with tempfile.TemporaryDirectory(prefix="fit-parallel-reopen-") as tmp:
        root = Path(tmp)
        if shutil.which("findmnt"):
            data["filesystem"] = subprocess.check_output(
                ["findmnt", "-n", "-o", "FSTYPE", "-T", tmp], text=True).strip()
        for bypass, name in [(True, "bypassedWorkerGate"), (False, "candidate")]:
            exe = build_checked(args, root, bypass)
            seed = run.roots(root, name + "-seed")
            generated = frames.process(args, exe, "sheet-sync", seed)
            if generated["count"] != args.rows:
                raise RuntimeError("Incomplete sheet seed")
            digest = digest or generated["digest"]
            if digest != generated["digest"]:
                raise RuntimeError("Control and candidate geometry differ")
            checks = []
            for mode, held in [("sheet", False)] * args.repeats + [("sheet-sync", False), ("sheet", True)]:
                # Open the closed source once to checkpoint and remove any idle sidecars.
                db, = seed[0].rglob("*.sqlite3")
                with closing(sqlite3.connect(db)) as seed_conn:
                    if seed_conn.execute("SELECT count(*) FROM fits").fetchone()[0] != args.rows:
                        raise RuntimeError("Incomplete durable seed")
                case = root / "reopen"
                shutil.copytree(seed[0].parent, case)
                result = measure(args, exe, case, mode, held)
                shutil.rmtree(case)
                checks.append(result)
                if result["digest"] != digest:
                    raise RuntimeError("Reopened geometry differs")
            failures = sum(check["hits"] != args.rows for check in checks)
            data["variants"][name] = dict(fallBackReopens=failures, trials=checks)
            args.output.write_text(json.dumps(data, indent=2) + "\n")
            if failures and not bypass:
                raise RuntimeError(f"{failures} candidate reopens fell back to solving")
    print(args.output)


if __name__ == "__main__":
    main()
