"""Kill a real importer in a transaction, after commit, and during legacy retirement."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from run import build, catalog_state, command, connection, invoke, roots, run


def replace_once(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError(f"Ambiguous or missing crash probe: {anchor}")
    return source.replace(anchor, replacement)


def build_probe(args, tmp, ordinary):
    # Preserve the uninstrumented production executable for all recovery and verification.
    clean_dir = tmp / "clean"
    shutil.copytree(ordinary.parent, clean_dir)
    src = tmp / "src-candidate"
    gate = """
internal static class ImportCrashGate {
    static int retired;
    internal static void Stop(string phase) {
        if (Environment.GetEnvironmentVariable("FIT_TEST_CRASH_PHASE") != phase) return;
        File.WriteAllText(Environment.GetEnvironmentVariable("FIT_TEST_CRASH_READY")!, phase);
        Thread.Sleep(Timeout.Infinite);
    }
    internal static void BeforeDelete(string path) {
        if (path.EndsWith(".fit",StringComparison.Ordinal)) Stop("committed");
    }
    internal static void AfterDelete(string path) {
        if (path.EndsWith(".fit",StringComparison.Ordinal) && Interlocked.Increment(ref retired)==2)
            Stop("partly-retired");
    }
}
"""
    (src / "ImportCrashGate.cs").write_text(gate)
    database = src / "FitCacheDatabaseV2.cs"
    code = database.read_text()
    methods=["public int ImportBatch("]
    if "public int ImportGeometryBatch(" in code:
        methods.append("public int ImportGeometryBatch(")
    for signature in methods:
        start=code.index(signature)
        end=code.index("\n    }",start)
        instrumented=replace_once(code[start:end],"Publish(db,token);",
            'global::ImportCrashGate.Stop("uncommitted");\n        Publish(db,token);')
        code=code[:start]+instrumented+code[end:]
    database.write_text(code)
    legacy = src / "FitStore.Legacy.cs"
    body = legacy.read_text()
    start = body.index("static void RetireLegacyFile(")
    end = body.index("\n    }", start)
    method = replace_once(body[start:end], "File.Delete(path);",
        "global::ImportCrashGate.BeforeDelete(path);\n        File.Delete(path);\n        global::ImportCrashGate.AfterDelete(path);")
    legacy.write_text(body[:start] + method + body[end:])
    command([args.dotnet, "build", "-c", "Release", src / "Runner.csproj", "--nologo",
             "-v", "quiet", "-p:UseSharedCompilation=false"], stdout=subprocess.PIPE)
    return clean_dir / ordinary.name, ordinary


def measure_case(args, tmp, phase, old, clean, armed, entry):
    rows, vertices, variants = 41, 256, 5
    where = roots(tmp, entry+"-"+phase)
    def execute(exe, mode, locations=where):
        return run(args, exe, mode, locations, rows, vertices, variants, data=True)
    command(invoke(args, clean, "newer", where, rows, vertices, variants))
    incumbent, = execute(clean, "receipt-windows")
    execute(old, "seed")
    expected = {entry["Id"]: entry for entry in execute(old, "receipt-windows")}
    assert len(expected) == rows and expected[incumbent["Id"]] != incumbent
    expected[incumbent["Id"]] = incumbent
    old_dir = where[1] / "ClothingFitCache59"
    unrelated = old_dir / "unrelated.txt"
    unrelated.write_bytes(b"preserve")
    path, = where[0].rglob("*.sqlite3")
    with connection(path) as db:
        db.execute("CREATE TABLE test_publications(addr BLOB NOT NULL, action TEXT NOT NULL)")
        for action in ("INSERT", "UPDATE"):
            db.execute(f"CREATE TRIGGER test_{action} AFTER {action} ON fits BEGIN "
                       f"INSERT INTO test_publications VALUES(NEW.addr,'{action}'); END")
    ready = tmp / (entry+"-"+phase + "-ready")
    env = dict(os.environ, FIT_TEST_CRASH_PHASE=phase, FIT_TEST_CRASH_READY=str(ready))
    proc = subprocess.Popen(invoke(args, armed, entry, where), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 30
        while not ready.exists():
            if proc.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError(f"{phase} importer did not reach probe (exit {proc.poll()})")
            time.sleep(.01)
        # A separate SQLite connection sees only the previously committed transaction.
        durable_before_kill = catalog_state(where)["fits"]
        external_before_kill = len(list(old_dir.glob("*.fit")))
    finally:
        if proc.poll() is None:
            proc.kill()
        stdout, stderr = proc.communicate(timeout=10)
        if stderr:
            print(stderr, flush=True)
    assert proc.returncode != 0
    if phase == "uncommitted":
        assert durable_before_kill == 1 and external_before_kill == rows
    else:
        assert 2 < durable_before_kill < rows
        assert external_before_kill == rows - (2 if phase == "partly-retired" else 0)
    assert catalog_state(where)["fits"] == durable_before_kill
    recovered = execute(clean, entry)
    state = catalog_state(where)
    assert state["fits"] == rows and not list(old_dir.glob("*.fit"))
    assert unrelated.read_bytes() == b"preserve"
    assert recovered["commits"] == rows - durable_before_kill
    # Read from another save directory so these checks cannot repair from a legacy file.
    other = tmp / (entry+"-"+phase + "-empty-save")
    other.mkdir()
    hit_check = execute(clean, "verify-import", (where[0], other))
    actual = {entry["Id"]: entry for entry in execute(clean, "receipt-windows", (where[0], other))}
    assert actual == expected and not list(other.iterdir())
    reread = execute(clean, "drain-legacy")
    assert reread["commits"] == 0 and catalog_state(where) == state
    with connection(path) as db:
        writes, changed, unique = db.execute(
            "SELECT count(*),count(CASE WHEN action='UPDATE' THEN 1 END),count(DISTINCT addr) FROM test_publications"
        ).fetchone()
        assert (writes, changed, unique) == (rows - 1, 0, rows - 1)
    return dict(phase=phase, entry=entry,seeded=rows, committedRowsBeforeKill=durable_before_kill,
                legacyFilesAtKill=external_before_kill, restartCommits=recovered["commits"],
                secondPassCommits=reread["commits"], totalNewSlots=writes, rewrittenSlots=changed,
                historyWindowsMatched=len(actual), postRecovery=state, independentSave=hit_check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", required=True, type=Path)
    parser.add_argument("--caller", required=True, type=Path)
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fit-import-crash-") as directory:
        tmp = Path(directory)
        old = build(args, tmp, baseline=True)
        clean, armed = build_probe(args, tmp, build(args, tmp))
        entries=["drain-legacy"]
        if "ImportGeometryBatch" in (args.caller/"Source/FitStore.Legacy.cs").read_text():
            entries.append("drain-auto")
        cases = [measure_case(args, tmp, phase, old, clean, armed,entry) for entry in entries
                 for phase in ("uncommitted", "committed", "partly-retired")]
    args.output.write_text(json.dumps(cases, indent=2) + "\n")
    print(json.dumps(cases, indent=2))


if __name__ == "__main__":
    main()
