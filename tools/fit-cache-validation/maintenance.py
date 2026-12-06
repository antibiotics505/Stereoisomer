"""Measure real provider sheet delivery while the same FitStore migrates or replaces other slots."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile

from frames import argv, build_variants, process, versions
from run import BASE_CALLER, BASE_CORE, PREV_CALLER, PREV_CORE, build, command, connection, disk, roots


def archive_op(a, exe, mode, where):
    cmd = argv(a, exe, mode, where) + [str(a.archive_rows), str(a.archive_vertices)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode:
        raise RuntimeError(f"{mode} failed: {proc.stderr}\n{proc.stdout[-400:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def catalogue(where):
    result = {"cacheTree": disk(where),
              "externalFitFiles": sum(1 for f in where[1].rglob("*.fit") if f.is_file())}
    databases = list(where[0].rglob("*.sqlite3"))
    if not databases:
        return result
    path, = databases
    with connection(path) as db:
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise RuntimeError("SQLite integrity_check failed")
        # This fixture writes archive records through the panel API and actors through the sheet API.
        result["activeArchiveRows"], result["archiveGeometryObjects"] = db.execute(
            "SELECT count(*),count(DISTINCT p) FROM fits WHERE fmt=5").fetchone()
        result["archiveGeometryBytes"] = db.execute(
            "SELECT coalesce(sum(length(data)),0) FROM payloads WHERE id IN (SELECT p FROM fits WHERE fmt=5)"
        ).fetchone()[0]
        result["activeSheetRows"] = db.execute("SELECT count(*) FROM fits WHERE fmt=15").fetchone()[0]
        result["freePageBytes"] = db.execute("PRAGMA page_size").fetchone()[0] * db.execute("PRAGMA freelist_count").fetchone()[0]
        edges = "SELECT p AS id FROM fits UNION ALL SELECT b FROM fits WHERE b IS NOT NULL"
        if db.execute("PRAGMA user_version").fetchone()[0] >= 2:
            edges += " UNION ALL SELECT h FROM fits WHERE h IS NOT NULL"
        expected = dict(db.execute("SELECT id,count(*) FROM (" + edges + ") GROUP BY id"))
        actual = dict(db.execute("SELECT id,refs FROM objects"))
        payloads = {r[0] for r in db.execute("SELECT id FROM payloads")}
        if expected != actual or set(expected) != payloads:
            raise RuntimeError("Orphan or unbalanced content reference")
    return result


def run_matrix(a, tmp):
    binaries = {"uat": build(a, tmp, baseline=True, frames=True)} if a.uat_only else build_variants(a, tmp)
    modes = (False, True) if a.uat_only and a.reverse else (True, False)
    all_cases = {}
    digest = None
    for v, exe in binaries.items():
        cases = all_cases[v] = {}
        for migration in modes:
            name = "migration" if migration else "reclamation"
            where = roots(tmp, v + "-" + name)
            # Warm even actors before creating the genuine legacy root: the foreground owns different slots.
            process(a, exe, "sheet-even", where, rows=(a.rows + 1) // 2)
            archive_op(a, binaries["uat"] if migration else exe, "maintenance-seed", where)
            before = catalogue(where)
            measure = archive_op(a, exe, "sheet-with-" + name, where)
            after = catalogue(where)
            if v != "uat":
                assert after["externalFitFiles"] == 0 and after["activeArchiveRows"] == a.archive_rows
                if not migration:
                    assert before["archiveGeometryObjects"] == a.archive_rows and after["archiveGeometryObjects"] == 1
                    assert after["archiveGeometryBytes"] < before["archiveGeometryBytes"] or a.archive_rows == 1
            archive = archive_op(a, exe, "maintenance-verify-" + ("original" if migration else "replacement"), where)
            restarted = process(a, exe, "sheet", where)
            if digest is None:
                digest = measure["digest"]
            if measure["count"] != a.rows or restarted["digest"] != digest or measure["digest"] != digest:
                raise RuntimeError(f"{v}: visible or reopened geometry differs")
            if v in ("lastPresentation", "candidate") and restarted["diskHits"] != a.rows:
                raise RuntimeError(f"{v}: foreground fits failed to persist")
            stats = measure["maintenance"]
            if stats["unitWorkMs"]["n"] < 1:
                raise RuntimeError("Maintenance trace missing")
            cases[name] = {
                "before": before, "afterDrainBeforeVerification": after,
                "foregroundAndMaintenance": measure, "archiveColdVerification": archive,
                "foregroundColdDiskHits": restarted["diskHits"], "foregroundColdDigest": restarted["digest"],
            }
            print(f"{v} {name}: {stats['completed']} archive rows, {stats['timedBatchMs']:.2f} ms, "
                  f"{stats['overlappedOwnerFramesMs']['n']} active owner frames overlapped", flush=True)
    return all_cases


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core", type=Path, required=True)
    p.add_argument("--caller", type=Path, required=True)
    p.add_argument("--dotnet", default="dotnet")
    p.add_argument("--rows", type=int, default=96)
    p.add_argument("--vertices", type=int, default=256)
    p.add_argument("--period-ms", type=int, default=8)
    p.add_argument("--burst", type=int, default=4)
    p.add_argument("--archive-rows", type=int, default=256)
    p.add_argument("--archive-vertices", type=int, default=1024)
    p.add_argument("--last-presentation-baseline", action="store_true", help="Also test the 0595f32 / 94cd7cb pair")
    p.add_argument("--uat-only", action="store_true", help="Run original UAT receipt scan and replacement only; --reverse swaps these two workloads")
    p.add_argument("--reverse", action="store_true")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if min(a.rows, a.vertices, a.period_ms, a.burst, a.archive_rows, a.archive_vertices) < 1:
        p.error("Use positive workload sizes")
    if a.rows + a.archive_rows > 512:
        p.error("This comparison includes UAT, which cannot persist over 512 records")
    a.maintenance = True
    a.source_hashes = {}
    os.environ["FIT_FRAME_TRACE"] = "1"
    with tempfile.TemporaryDirectory(prefix="apparel-maintenance-") as wd:
        cases = run_matrix(a, Path(wd))
    result = {"mode": "same process and same FitStore; independent actor and archive slots",
              "uatLegacy": "UAT reads its native receipt catalogue; it has no conversion step",
              "gate": "Release at first maintenance operation; gate wait excluded. No pacing inside maintenance.",
              "windows": "Milliseconds. Overlap includes only intersecting measured intervals, without extrapolating to later frames.",
              "rawWindows": "activeOwnerWindows and ownerSheetWindows are [start,end]; maintenanceUnits are [start,duration]. All relative to scheduled frame origin.",
              "order": list(cases), "rows": a.rows, "vertices": a.vertices, "periodMs": a.period_ms,
              "burst": a.burst, "archiveRows": a.archive_rows, "archiveVertices": a.archive_vertices,
              "source": {name: versions(a)[name] for name in cases}, "uat": [BASE_CORE, BASE_CALLER], "previous": [PREV_CORE, PREV_CALLER],
              "sdk": command([a.dotnet, "--version"], stdout=subprocess.PIPE).stdout.strip(),
              "os": platform.platform(), "sourceFileSha256": a.source_hashes, "results": cases}
    a.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
