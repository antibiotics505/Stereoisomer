#!/usr/bin/env python3
"""Exercise only the published storage/worker C# sources. Requires Python 3.9+ and .NET SDK 8+."""
import argparse
import hashlib
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

from inspect_store import allocated_bytes


BASE_CORE = "fdf4a97b6d4ebdb55750febb2e572f7ccc9a2b70"
BASE_CALLER = "28897972895844a982899e5947fd648567548b44"
PREV_CORE = "8d52f2d67f513392a28bf9b4c3f8f128a0e06c1d"
PREV_CALLER = "e971d155cd4d01eac4eeca4e9914544232718f08"
LAST_PRESENTATION_CORE = "0595f324c7db3fbe64c6df9b73d07ee444aca186"
LAST_PRESENTATION_CALLER = "94cd7cbb3beacb9f222418ff9a38eb7827100b41"
HERE = Path(__file__).resolve().parent


def command(args, **kwargs):
    return subprocess.run([str(arg) for arg in args], check=True, text=True, **kwargs)


def git_text(repo, revision, path):
    return command(["git", "-C", repo, "show", f"{revision}:{path}"], stdout=subprocess.PIPE).stdout


def bridge(source):
    # Compile the public V1 storage facade verbatim. Adjacent figure/render facades require proprietary assemblies.
    start = source.index("public static class FitCacheStorageV1")
    end = source.index("\n}", start) + len("\n}")
    return "namespace SharedFigureRuntime.Contracts;\n" + source[start:end] + "\n"


def build(args, tmp, baseline=False, *, previous=False, frames=False, last_presentation=False):
    if sum((baseline, previous, last_presentation)) > 1:
        raise ValueError("Choose one pinned build")
    if baseline:
        name, core_ref, caller_ref = "baseline", BASE_CORE, BASE_CALLER
    elif previous:
        name, core_ref, caller_ref = "previous", PREV_CORE, PREV_CALLER
    elif last_presentation:
        name, core_ref, caller_ref = "lastPresentation", LAST_PRESENTATION_CORE, LAST_PRESENTATION_CALLER
    else:
        name, core_ref, caller_ref = "candidate", None, None
    pinned = core_ref is not None
    src = tmp / f"src-{name}"
    src.mkdir()
    core_sub = "SharedCore/Source/"
    caller_sub = "Source/"

    def record_source(path, body):
        if hasattr(args, "source_hashes"):
            args.source_hashes.setdefault("uat" if baseline else name, {})[path] = hashlib.sha256(body.encode("utf8")).hexdigest()

    def copy(repo, revision, path):
        body = git_text(repo, revision, path) if pinned else (repo / path).read_text(encoding="utf8")
        (src / Path(path).name).write_text(body, encoding="utf8")
        record_source(path, body)

    copy(args.caller, caller_ref, caller_sub + "FitWork59.cs")
    copy(args.caller, caller_ref, caller_sub + "FitStore.cs")
    copy(args.core, core_ref, core_sub + "FitDiskStorage.cs")
    contracts_path = core_sub + "ConsumerContractsV1.cs"
    contracts = git_text(args.core, core_ref, contracts_path) if pinned else (args.core / contracts_path).read_text(encoding="utf8")
    record_source(contracts_path, contracts)
    (src / "FitCacheStorageV1.cs").write_text(bridge(contracts), encoding="utf8")
    if not baseline:
        for repo, sub, pattern in [(args.core, core_sub, "*Fit*.cs"), (args.caller, caller_sub, "FitStore*.cs")]:
            ref = core_ref if repo == args.core else caller_ref
            if pinned:
                from fnmatch import fnmatch
                paths = [Path(v) for v in command(["git", "-C", repo, "ls-tree", "-r", "--name-only", ref, sub],
                                                   stdout=subprocess.PIPE).stdout.splitlines()]
                paths = [p for p in paths if fnmatch(p.name, pattern)]
            else:
                paths = [p.relative_to(repo) for p in (repo / sub).glob(pattern)]
            for path in paths:
                if not (src / path.name).exists():
                    copy(repo, ref, path.as_posix())
        if not frames:
            (src / "PackShim.cs").write_text(
            "namespace RatkinFacePlaybackTest;\n"
            "internal static class PlaybackMod { public sealed class PackData { public string RootDir => throw new "
            'InvalidOperationException("The test must pass an explicit install directory."); } '
            "public static PackData Pack => throw new InvalidOperationException(); }\n", encoding="utf8")
        if (HERE / "CodecChecks.cs").is_file():
            shutil.copy2(HERE / "CodecChecks.cs", src)
        if not previous:
            for fixture in ("ReceiptChecks.cs", "WriterChecks.cs", "GateChecks.cs"):
                if (HERE / fixture).is_file():
                    shutil.copy2(HERE / fixture, src)
    if frames:
        for f in ("AutomaticClothingFit59.cs","ClothingFitCache59.cs","ReferenceAdapter59.cs"):
            copy(args.caller, caller_ref, caller_sub + f)
        if not baseline and not previous:
            copy(args.caller, caller_ref, caller_sub + "SheetFitWork59.cs")
        copy(args.core, core_ref, core_sub + "SoftLayerContact.cs")
        for f in ("FramePerf.cs","GameFixture.cs"):
            shutil.copy2(HERE / f,src)
        # Observe production method entry/exit only in this instrumented executable.
        # Scopes time the existing bodies including exceptional returns; no implementation is replaced.
        if not getattr(args,"light_auto",False) or baseline:
            instrument_frames(src, geometry=not getattr(args,"original_direct",False))
        if getattr(args,"maintenance",False):
            shutil.copy2(HERE/"MaintenanceChecks.cs",src)
            if baseline:
                path=src/"FitStore.cs"
                code=path.read_text()
                marker="foreach(var entry in entries){"
                if code.count(marker)!=1:raise RuntimeError("Legacy receipt scan moved")
                path.write_text(code.replace(marker,marker+'\nusing var fixtureScan=global::FramePerf.Observe("receiptEntry",entry.Name);'))
    shutil.copy2(HERE / "Program.cs", src)
    major = int(command([args.dotnet, "--version"], stdout=subprocess.PIPE).stdout.split(".")[0])
    target = f"net{major}.0"
    flags = "BASELINE" if baseline else ("CANDIDATE;CODEC_CHECKS" if (src / "CodecChecks.cs").is_file() else "CANDIDATE")
    if (src / "ReceiptChecks.cs").exists(): flags += ";RECEIPT_CHECKS"
    if (src / "GateChecks.cs").exists(): flags += ";GATE_CHECKS"
    if (src / "WriterChecks.cs").exists(): flags += ";WRITER_CHECKS"
    if previous:
        flags += ";PREVIOUS"
    if frames:
        flags += ";FRAME_BENCH"
    if (src/"MaintenanceChecks.cs").is_file():
        flags += ";MAINTENANCE"
    entry = "FramePerf" if frames else "Program"
    (src / "Runner.csproj").write_text(
        f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><StartupObject>{entry}</StartupObject>'
        f'<TargetFramework>{target}</TargetFramework><ImplicitUsings>enable</ImplicitUsings>'
        '<Nullable>enable</Nullable><AllowUnsafeBlocks>true</AllowUnsafeBlocks>'
        f'<DefineConstants>{flags}</DefineConstants></PropertyGroup></Project>\n', encoding="utf8")
    (src / "NuGet.Config").write_text(
        '<configuration><packageSources><clear/></packageSources></configuration>', encoding="utf8")
    # No downloaded packages or substitutions for the storage implementation.
    proc = subprocess.run([args.dotnet, "build", "-c", "Release", str(src / "Runner.csproj"), "--nologo",
                           "-v", "quiet", "-p:UseSharedCompilation=false"], text=True, capture_output=True)
    if proc.returncode:
        raise RuntimeError(proc.stdout + proc.stderr)
    return src / f"bin/Release/{target}/Runner.dll"


def instrument_frames(src, *, geometry=True):
    def scope(file, marker, label, key):
        path = src / file
        code = path.read_text()
        if code.count(marker) != 1:
            raise RuntimeError(f"Cannot uniquely instrument {file} {marker}")
        start = code.index(marker)
        brace = code.index("{", start)
        assert ";" not in code[start:brace] and "=>" not in code[start:brace]
        code = code[:brace+1] + f'\nusing var frameProbe = global::FramePerf.Observe("{label}",{key});\n' + code[brace+1:]
        path.write_text(code)
    scope("FitStore.cs","bool Commit(string key,", "storeCommit", "key")
    path=src / "FitStore.cs"
    code=path.read_text()
    marker="Interlocked.Increment(ref Commits);" if "Interlocked.Increment(ref Commits);" in code else "Commits++;"
    # Match the standalone payload commit; migration/epoch counters are unrelated.
    import re
    code,n=re.subn("(?<![A-Za-z])"+re.escape(marker),marker+" global::FramePerf.Published(key);",code)
    if n!=1: raise RuntimeError("Payload-commit counter moved")
    path.write_text(code)
    scope("FitWork59.cs", " Execute(IFitKernel solver,", "panelWorker", "key")
    if (src/"FitCacheDatabaseV2.cs").exists():
        scope("FitPayloadCodecV2.cs"," Pack(byte[] payload,","codecPack",'""')
        scope("FitPayloadCodecV2.cs"," Unpack(byte[] data,","codecUnpack",'""')
        if geometry and (src/"FitGeometryEncoding.cs").is_file():
            # Both the installed provider writer and standalone PackGeometry enter here.
            # Keep the original direct migration estimator's probes exactly as published.
            scope("FitGeometryEncoding.cs","static GeometryPackets Create(","codecGeometryPack",'""')
            if " GeometryForWrite(" in (src/"FitCacheDatabaseV2.cs").read_text():
                scope("FitCacheDatabaseV2.cs","FitPayloadCodecV2.GeometryPackets GeometryForWrite(","geometryPlanLookup",'""')
        path=src/"FitCacheDatabaseV2.cs"
        code=path.read_text()
        for sql,label in [("BEGIN IMMEDIATE","sqliteBeginWriter"),("COMMIT","sqliteCommit")]:
            phrase=f'db.Run("{sql}");'
            if phrase not in code: raise RuntimeError("SQLite transaction probe moved")
            code=code.replace(phrase, f'using(global::FramePerf.Observe("{label}")) '+phrase)
        path.write_text(code)
    else:
        path=src/"FitDiskStorage.cs"
        code=path.read_text()
        phrase="taken=mutex.WaitOne(TimeSpan.FromMilliseconds(150));"
        assert code.count(phrase)==1
        path.write_text(code.replace(phrase,'using(global::FramePerf.Observe("legacyMutexWait")) '+phrase))
        scope("FitDiskStorage.cs","void Atomic(string root,","atomicFilePublication",'""')
    if (src / "FitStore.Legacy.cs").exists():
        code=(src/"FitStore.Legacy.cs").read_text()
        entry="void PrepareLegacyRow(" if "void PrepareLegacyRow(" in code else "void ImportOne("
        scope("FitStore.Legacy.cs",entry,"importRow","stem")
    if (src / "SheetFitWork59.cs").exists():
        scope("SheetFitWork59.cs","SheetAnswer ComputeSheet(", "sheetSolveWorker","input.Key")
        scope("SheetFitWork59.cs"," TryReadSheet(SheetInput input,", "sheetReadWorker","input.Key")


def roots(tmp, name):
    case = tmp / name
    install, saves = case / "install", case / "saves"
    install.mkdir(parents=True)
    saves.mkdir()
    return install, saves


def invoke(args, exe, mode, where, rows=1, vertices=128, variants=1, scenario="dense"):
    return [str(v) for v in (args.dotnet, exe, mode, *where, rows, vertices, variants, scenario)]


def run(args, exe, mode, where, rows=1, vertices=128, variants=1, data=False, scenario="dense"):
    out = command(invoke(args, exe, mode, where, rows, vertices, variants, scenario), stdout=subprocess.PIPE).stdout.strip()
    if not data:
        return out
    return json.loads(out.splitlines()[-1])


def disk(where):
    files = [p for root in where for p in root.rglob("*") if p.is_file() and not p.is_symlink()]
    sizes = [p.stat() for p in files]
    blocks = [allocated_bytes(p, st) for p, st in zip(files, sizes)]
    allocated = sum(blocks) if all(b is not None for b in blocks) else None
    return {"logicalBytes": sum(s.st_size for s in sizes), "allocatedBytes": allocated, "files": len(files)}


def fingerprints(where):
    return {p: (p.stat().st_size, p.stat().st_mtime_ns) for root in where for p in root.rglob("*") if p.is_file()}


def evict_hint(where):
    if not hasattr(os, "posix_fadvise"):
        return False
    for root in where:
        for p in root.rglob("*"):
            if p.is_file():
                try:
                    with p.open("rb") as f:
                        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                except OSError:
                    return False
    return True


def check_readonly(args, exe, tmp):
    where = roots(tmp,"denied")
    mode = where[0].stat().st_mode
    try:
        where[0].chmod(0o555)
        if os.access(where[0], os.W_OK):
            return "skipped: OS user can write through read-only permissions"
        result = run(args, exe, "denied", where)
        assert not any(where[1].rglob("*")), "Unwritable install leaked a cache into saves"
        return result
    finally:
        where[0].chmod(mode)


def interrupt(args, exe, tmp):
    where = roots(tmp,"interrupted")
    run(args, exe, "seed", where, rows=1)
    proc = subprocess.Popen(invoke(args, exe, "hold", where), stdout=subprocess.PIPE, text=True)
    try:
        limit = time.monotonic() + 12
        while time.monotonic() < limit:
            if proc.poll() is not None:
                raise RuntimeError(f"Crash writer exited early ({proc.returncode})")
            journals = list(where[0].rglob("*-wal"))
            if (where[0].parent / "writer-in-tx").exists() and journals and journals[0].stat().st_size > 32:
                break
            time.sleep(.01)
        else:
            raise RuntimeError("No uncommitted WAL frames observed before deadline")
    finally:
        proc.kill()
        proc.wait()
    run(args, exe, "recover", where)
    return "SIGKILL after 8 MiB write spilled uncommitted WAL frames; old row, exact-key miss and subsequent replacement verified"


@contextmanager
def connection(path):
    con = sqlite3.connect(path)
    try:
        with con:
            yield con
    finally:
        # sqlite3.Connection.__exit__ commits but does not close the handle.
        con.close()


def catalog_state(where):
    db, = where[0].rglob("*.sqlite3")
    with connection(db) as con:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        fits = con.execute("SELECT count(*) FROM fits").fetchone()[0]
        actual = dict(con.execute("SELECT id,refs FROM objects"))
        encoded = {row[0] for row in con.execute("SELECT id FROM payloads")}
        cols = {r[1] for r in con.execute("PRAGMA table_info(fits)")}
        edges = "SELECT p AS id FROM fits UNION ALL SELECT b FROM fits WHERE b IS NOT NULL"
        if "h" in cols: edges += " UNION ALL SELECT h FROM fits WHERE h IS NOT NULL"
        references = dict(con.execute("SELECT id,count(*) FROM ("+edges+") GROUP BY id"))
        geometries = con.execute("SELECT count(distinct p) FROM fits").fetchone()[0]
        assert set(actual) == encoded and actual == references, "Leaked or missing blob references"
    return {"fits": fits, "geometryBlobs": geometries, "liveBlobs": len(actual), "databaseBytes": db.stat().st_size}


def race(args, exe, tmp):
    where = roots(tmp,"race")
    parent = where[0].parent
    children = [subprocess.Popen(invoke(args,exe,"race",where,rows=24),stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE,text=True) for _ in range(2)]
    attempts = []
    try:
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline and len(list(parent.glob("ready-*"))) < len(children):
            time.sleep(.01)
        assert len(list(parent.glob("ready-*"))) == len(children), "Workers failed to reach barrier"
        (parent / "go").touch()
        for child in children:
            _,stderr=child.communicate(timeout=20)
            attempts.append({"exitCode":child.returncode,"message":stderr.splitlines()[:1]})
        accepted=all(r["exitCode"]==0 for r in attempts)
        if not accepted:
            expected=all(r["exitCode"]==0 or (r["message"] and "Write rejected at" in r["message"][0])
                         for r in attempts)
            if not (getattr(args,"collect_race_rejections",False) and expected and any(r["exitCode"]==0 for r in attempts)):
                raise AssertionError(f"Concurrent first-open/write failed: {attempts}")
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait()
    result = catalog_state(where)
    assert result["fits"] == 24 and result["geometryBlobs"] == 1
    run(args,exe,"bench",where,rows=24)
    result.update(allFirstAttemptsAccepted=accepted,attempts=attempts,independentlyVerifiedRecords=24)
    return result


def replace_and_repair(args, exe, tmp):
    where = roots(tmp,"replace")
    count = 64
    run(args,exe,"seed",where,rows=count,variants=count)
    before = catalog_state(where)
    run(args,exe,"replace",where,rows=count)
    after = catalog_state(where)
    assert after["fits"] == count and after["geometryBlobs"] == 1 and after["databaseBytes"] < before["databaseBytes"], (
        "Obsolete references or disk pages were retained", before, after)
    damaged = roots(tmp,"damage")
    run(args,exe,"seed",damaged)
    db, = damaged[0].rglob("*.sqlite3")
    with connection(db) as con:
        con.execute("UPDATE payloads SET data=zeroblob(length(data)) WHERE id=(SELECT p FROM fits LIMIT 1)")
    run(args,exe,"repair",damaged)
    catalog_state(damaged)
    return {"before": before, "after": after, "damagedPayload": "miss, regenerate, bit-exact hit"}


def integrity_and_tail(args, exe, tmp):
    where = roots(tmp,"tail")
    run(args, exe, "seed", where, rows=2)
    db, = where[0].rglob("*.sqlite3")
    good_length = db.stat().st_size
    with db.open("ab") as f:
        f.write(bytes(range(91))); f.flush(); os.fsync(f.fileno())
    run(args, exe, "bench", where, rows=2)
    run(args, exe, "missing", where)
    with connection(db) as con:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    return {"validPrefixLength": good_length, "appended": 91, "lengthAfterReopen": db.stat().st_size}


def regress(args, executables, tmp):
    result = {}
    for name, exe in executables.items():
        result[name] = {mode: run(args, exe, mode, roots(tmp, name + "-" + mode)) for mode in ("regress", "work")}
    if "candidate" not in executables:
        return result
    exe = executables["candidate"]
    result["candidate"]["readOnly"] = check_readonly(args, exe, tmp)
    result["candidate"]["interruption"] = interrupt(args, exe, tmp)
    result["candidate"]["concurrentFirstOpen"] = race(args, exe, tmp)
    result["candidate"]["replacementAndRepair"] = replace_and_repair(args, exe, tmp)
    invalid_epoch = roots(tmp,"invalid-epoch")
    run(args,exe,"seed",invalid_epoch)
    db, = invalid_epoch[0].rglob("*.sqlite3")
    for change in ["UPDATE state SET epoch=-1 WHERE id=1","DELETE FROM state"]:
        with connection(db) as con:
            con.execute(change)
        run(args,exe,"denied",invalid_epoch)
    result["candidate"]["invalidEpoch"] = "negative and missing generations both produced exact memory-only worker results"
    result["candidate"]["trailingBytes"] = integrity_and_tail(args, exe, tmp)
    duplicate = roots(tmp, "duplicate")
    run(args, exe, "seed", duplicate, rows=2)
    before = fingerprints(duplicate)
    second = run(args, exe, "seed", duplicate, rows=2, data=True)
    assert second["writes"] == 0 and fingerprints(duplicate) == before, "Repeat generated a payload write or changed database"
    result["candidate"]["duplicate"] = "zero payload commits and identical file sizes/mtimes across process restart"
    isolated = roots(tmp, "cross-saves")
    run(args,exe,"seed",isolated,rows=3)
    other_saves = isolated[0].parent / "other-saves"
    other_saves.mkdir()
    run(args,exe,"bench",(isolated[0],other_saves),rows=3)
    shutil.rmtree(isolated[0])  # Only the disposable install created by roots() for this test.
    assert not list(isolated[1].rglob("*")) and not list(other_saves.rglob("*"))
    result["candidate"]["uninstall"] = "same install hit from a second save-data root; removing install left both test save roots empty"
    result["candidate"]["over512"] = run(args, exe, "seed", roots(tmp, "over512"), rows=520, vertices=8, data=True)
    if "baseline" in executables:
        where = roots(tmp,"migration")
        run(args, executables["baseline"], "legacy", where)
        result["candidate"]["migration"] = run(args, exe, "migrate", where)
        result["candidate"]["migrationReopen"] = run(args, exe, "migrate", where)
        external = sorted(p.name for p in where[1].rglob("*") if p.is_file())
        assert external == ["unrelated.txt"], f"recognized legacy files left in external cache: {external}"
        result["candidate"]["legacyExternalRemaining"] = external
        conflict = roots(tmp, "migration-conflict")
        old = roots(tmp, "staged-external")
        run(args, exe, "newer", conflict)
        run(args, executables["baseline"], "legacy", old)
        shutil.move(str(old[1] / "ClothingFitCache59"), conflict[1])
        run(args, exe, "prefer-newer", conflict)
        result["candidate"]["migrationConflict"] = "newer slot wins interrupted/repeated imports"
    return result


def bench(args, executables, tmp):
    report = []
    for scenario, variants in [("shared", max(1, args.rows // 16)), ("unique", args.rows), ("sparse", args.rows)]:
        for name, exe in executables.items():
            where = roots(tmp, f"{scenario}-{name}")
            writes = run(args, exe, "seed", where, args.rows, args.vertices, variants, data=True, scenario=scenario)
            usage = disk(where)
            hint = evict_hint(where)
            timings = run(args, exe, "bench", where, args.rows, args.vertices, variants, data=True, scenario=scenario)
            print(f"{name} {scenario}: {usage['logicalBytes']} logical bytes, {timings['warmP95ms']:.3f} ms warm p95",
                  file=sys.stderr)
            report.append(dict(backend=name, scenario=scenario, evictionHintSubmitted=hint, **writes, **usage, **timings))
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core", type=Path, required=True)
    p.add_argument("--caller", type=Path, required=True)
    p.add_argument("--dotnet", default="dotnet")
    p.add_argument("--rows", type=int, default=384)
    p.add_argument("--vertices", type=int, default=256)
    p.add_argument("--only", choices=["baseline", "candidate", "both"], default="both")
    p.add_argument("--task", choices=["all", "regression", "bench"], default="all")
    p.add_argument("--collect-race-rejections",action="store_true",
                   help="Record explicit one-shot public write rejections while continuing if another writer finished and every row verifies. Default treats any rejection as an error.")
    p.add_argument("--output", type=Path, help="Optional JSON evidence path")
    args = p.parse_args()
    if min(args.rows,args.vertices) < 1 or (args.only != "candidate" and args.rows > 512):
        p.error("Use positive sizes; above 512 rows requires --only candidate (published baseline cap).")
    with tempfile.TemporaryDirectory(prefix="fit-cache-validation-") as tmpname:
        tmp = Path(tmpname)
        executables = {name: build(args, tmp, name == "baseline") for name in ("baseline","candidate")
                       if args.only in ("both",name)}
        results = {"fixture": "synthetic float32: shared/dense (16 keys per geometry), unique/dense, or two float32 words changed per key on one shared basis",
                   "sdk": command([args.dotnet,"--version"], stdout=subprocess.PIPE).stdout.strip(),
                   "runtime": command([args.dotnet,"--list-runtimes"], stdout=subprocess.PIPE).stdout.strip(),
                   "platform": sys.platform, "cpu": os.cpu_count(), "coreBaseline": BASE_CORE, "callerBaseline": BASE_CALLER}
        if args.task in ("all","regression"):
            results["regression"] = regress(args, executables, tmp)
        if args.task in ("all","bench"):
            results["benchmarks"] = bench(args, executables, tmp)
        evidence = json.dumps(results, indent=2)
        if args.output:
            args.output.write_text(evidence + "\n", encoding="utf8")
        print(evidence)


if __name__ == "__main__":
    main()
