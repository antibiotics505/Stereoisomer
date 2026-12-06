"""Run published and working-tree storage/worker variants. Only synthetic inputs and disposable paths."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

from run import (BASE_CORE, BASE_CALLER, PREV_CORE, PREV_CALLER, LAST_PRESENTATION_CORE,
                 LAST_PRESENTATION_CALLER, build, command, disk, evict_hint, roots, connection)


def versions(a):
    pairs = {"uat": [BASE_CORE, BASE_CALLER], "previous": [PREV_CORE, PREV_CALLER]}
    if a.last_presentation_baseline:
        pairs["lastPresentation"] = [LAST_PRESENTATION_CORE, LAST_PRESENTATION_CALLER]
    pairs["candidate"] = "paired working trees"
    return pairs


def build_variants(a, out):
    binaries = {name: build(a, out, name=="uat", previous=name=="previous", frames=True,
                            last_presentation=name=="lastPresentation") for name in versions(a)}
    if set(binaries) != set(a.source_hashes):
        raise RuntimeError("Source fingerprints do not match the executable variants")
    return dict(reversed(list(binaries.items()))) if a.reverse else binaries


def argv(a, exe, mode, where, burst=None,rows=None):
    return [str(v) for v in (a.dotnet, exe, mode, *where, rows or a.rows, a.vertices, a.period_ms, burst or a.burst)]


def process(a, exe, mode, where, **kw):
    proc = subprocess.run(argv(a,exe,mode,where,**kw),text=True,capture_output=True,timeout=105)
    if proc.returncode:
        raise RuntimeError(f"{mode} failed\n{proc.stderr}\n{proc.stdout[-800:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


@contextlib.contextmanager
def pressure(root):
    # Fixed-size overwrite and real fsync on the cache volume; I/O completed depends on the host.
    stop=threading.Event(); started=threading.Event()
    metrics={"chunkBytes":65536,"fileBytes":2097152,"fsyncs":0}
    def work():
        data=b"F"*metrics["chunkBytes"]
        with (root/"pressure.bin").open("wb",buffering=0) as f:
            f.truncate(metrics["fileBytes"])
            while not stop.is_set():
                f.write(data);os.fsync(f.fileno());metrics["fsyncs"]+=1;started.set()
                if f.tell()>=metrics["fileBytes"]: f.seek(0)
                stop.wait(.001)
    thread=threading.Thread(target=work);thread.start()
    try:
        if not started.wait(3): raise RuntimeError("Pressure writer never became active")
        yield metrics
    finally:
        stop.set();thread.join()


def lock_case(a, exe, name, where,mode="sheet"):
    control=where[0].parent
    for f in ("started","locked","release"): (control/f).unlink(missing_ok=True)
    holder=None;con=None
    try:
        if name=="uat":
            holder=subprocess.Popen(argv(a,exe,"legacy-lock",where),stdout=subprocess.DEVNULL)
            deadline=time.monotonic()+5
            while not (control/"locked").exists() and time.monotonic()<deadline: time.sleep(.002)
            if not (control/"locked").exists(): raise RuntimeError("Baseline mutex not held")
            (control/"started").unlink(missing_ok=True)
        else:
            db,=where[0].rglob("*.sqlite3")
            con=sqlite3.connect(db);con.execute("BEGIN IMMEDIATE")
        worker=subprocess.Popen(argv(a,exe,mode,where),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        deadline=time.monotonic()+10
        while not (control/"started").exists() and time.monotonic()<deadline: time.sleep(.001)
        if not (control/"started").exists(): raise RuntimeError("Frame worker did not start")
        time.sleep(.6)
        if con: con.rollback();con.close();con=None
        (control/"release").touch()
        out,err=worker.communicate(timeout=95)
        if worker.returncode: raise RuntimeError(err)
        r=json.loads(out.strip().splitlines()[-1]);r["writerHoldMs"]=600
        return r
    finally:
        if con: con.close()
        (control/"release").touch()
        if holder: holder.wait(timeout=10)


def check_database(where, expected):
    dbs=list(where[0].rglob("*.sqlite3"))
    if not dbs:
        return len(list(where[1].rglob("*.fit")))
    with connection(dbs[0]) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
        rows=db.execute("SELECT count(*) FROM fits").fetchone()[0]
    return rows


def matrix(a,tmp,exes):
    results={};common={}
    def keep(name,case,row):
        results[name][case]=row
        if "digest" in row:
            assert row["count"]==row["rows"]
            digest=common.setdefault(case,row["digest"])
            if digest!=row["digest"]: raise RuntimeError(f"{case}: geometry bits differ in {name}")
        print(f"{name}: {case} OK",file=sys.stderr)
    for name,exe in exes.items():
        results[name]={}
        where=roots(tmp,f"raw-{name}")
        keep(name,"firstWrite",dict(process(a,exe,"micro-write",where),**disk(where)))
        keep(name,"repeatWrite",process(a,exe,"micro-repeat",where))
        assert results[name]["repeatWrite"]["commits"]==0
        hinted=evict_hint(where)
        keep(name,"coldWarmRead",dict(process(a,exe,"micro-read",where),evictionHint=hinted))
        size=disk(where)
        keep(name,"slotReplacement",dict(process(a,exe,"micro-replace",where),before=size,after=disk(where)))
        migration=roots(tmp,f"migration-{name}")
        process(a,exes["uat"],"micro-write",migration)
        keep(name,"legacyFirstAccess",dict(process(a,exe,"micro-migration",migration),after=disk(migration)))
        if name!="uat":
            assert not list(migration[1].rglob("*.fit"))
        bulk=roots(tmp,f"bulk-{name}")
        process(a,exes["uat"],"micro-write",bulk)
        keep(name,"bulkMigration",process(a,exe,"micro-bulk",bulk))
        # Use the same save profile, separate simulated game session/process. The UAT store lives in that profile.
        sheets=roots(tmp,f"sheets-{name}")
        keep(name,"sheetBurst",process(a,exe,"sheet",sheets))
        contact=roots(tmp,f"contact-{name}")
        deformed=process(a,exe,"sheet-contact",contact,rows=min(3,a.rows))
        assert deformed["changedVertices"]>0
        keep(name,"contactGeometry",deformed)
        sync=roots(tmp,f"sync-api-{name}")
        how_many=min(8,a.rows)
        keep(name,"noCallbackCold",process(a,exe,"sheet-sync",sync,rows=how_many))
        hot=process(a,exe,"sheet-sync",sync,rows=how_many)
        if hot["diskHits"]!=how_many:raise RuntimeError("No-callback public path failed to reuse persisted results")
        keep(name,"noCallbackReopen",hot)
        persisted=check_database(sheets,a.rows)
        results[name]["sheetBurst"]["persistedRows"]=persisted
        if persisted!=a.rows: raise RuntimeError(f"{name}: {persisted}/{a.rows} sheet fits durable after drain")
        warmram=roots(tmp,f"warm-ram-{name}")
        keep(name,"warmJitRam",process(a,exe,"sheet-ram",warmram))
        assert results[name]["warmJitRam"]["ramHits"]==a.rows
        warmjit=roots(tmp,f"warm-jit-{name}")
        keep(name,"warmJitFirstFit",process(a,exe,"sheet-jit",warmjit))
        evict_hint(sheets)
        keep(name,"crossSaveFreshProcess",process(a,exe,"sheet",sheets))
        assert results[name]["crossSaveFreshProcess"]["diskHits"]==a.rows
        keep(name,"busyWriterReads",lock_case(a,exe,name,sheets))
        mixed=roots(tmp,f"mixed-{name}")
        process(a,exe,"sheet-even",mixed,rows=(a.rows+1)//2)
        mixed_run=lock_case(a,exe,name,mixed)
        mixed_run["persistedRowsAfterDrain"]=check_database(mixed,a.rows)
        keep(name,"busyWriterMixedHitsWrites",mixed_run)
        check=process(a,exe,"sheet",mixed)
        mixed_run["diskHitsOnIndependentReopen"]=check["diskHits"]
        if check["digest"]!=mixed_run["digest"]:raise RuntimeError("Wrong geometry after contention")
        if name in ("lastPresentation","candidate") and check["diskHits"]!=a.rows:raise RuntimeError(f"missing persisted rows after recovery: {check['diskHits']}/{a.rows}")
        loaded=roots(tmp,f"disk-load-{name}")
        with pressure(loaded[0].parent) as io:
            result=process(a,exe,"sheet",loaded)
        keep(name,"sheetBurstDiskPressure",dict(result,pressure=io))
        panel=roots(tmp,f"panels-{name}")
        keep(name,"batchPrewarm",process(a,exe,"panel-warm",panel))
        keep(name,"runtimeAfterPrewarm",process(a,exe,"panel-live",panel))
        assert results[name]["runtimeAfterPrewarm"]["diskHits"]==a.rows
        cold=roots(tmp,f"panel-live-{name}")
        keep(name,"panelBurst",process(a,exe,"panel-live",cold))
        panelmixed=roots(tmp,f"panel-mixed-{name}")
        process(a,exe,"panel-even",panelmixed,rows=(a.rows+1)//2)
        result=lock_case(a,exe,name,panelmixed,"panel-live")
        result["persistedRowsAfterDrain"]=check_database(panelmixed,a.rows)
        keep(name,"panelBusyWriterMixed",result)
        after=process(a,exe,"panel-live",panelmixed)
        result["diskHitsOnIndependentReopen"]=after["diskHits"]
        if result["digest"]!=after["digest"] or (name in ("lastPresentation","candidate") and after["diskHits"]!=a.rows):raise RuntimeError("panel writer did not converge")
    if a.rows>=2:
        # Read an actual schema-1 database without upgrading. Add one distinct record to trigger schema-2 migration.
        migr=roots(tmp,"published-v1-database")
        old_count=min(32,a.rows-1)
        process(a,exes["previous"],"micro-write",migr,rows=old_count)
        database,=migr[0].rglob("*.sqlite3")
        def version():
            with connection(database) as con:return con.execute("PRAGMA user_version").fetchone()[0]
        assert version()==1
        before=process(a,exes["candidate"],"micro-read",migr,rows=old_count)
        assert version()==1
        write=process(a,exes["candidate"],"micro-write",migr,rows=old_count+1)
        assert version()==2 and write["commits"]==1
        after=process(a,exes["candidate"],"micro-read",migr,rows=old_count+1)
        results["candidate"]["schema1DatabaseUpgrade"]={"readOnlyVersion":1,"postWriteVersion":2,"beforeHits":before["hits"],"afterHits":after["hits"]}
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",required=True,type=Path);p.add_argument("--caller",required=True,type=Path)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--rows",type=int,default=96)
    p.add_argument("--vertices",type=int,default=256);p.add_argument("--period-ms",type=int,default=8)
    p.add_argument("--burst",type=int,default=4)
    p.add_argument("--last-presentation-baseline", action="store_true", help="Also test the 0595f32 / 94cd7cb pair")
    p.add_argument("--raw",action="store_true",help="Include individual stage/frame/ready/durable samples")
    p.add_argument("--reverse",action="store_true",help="Execute the version matrix in reverse order")
    p.add_argument("--output",type=Path);p.add_argument("--build-cache",type=Path,help="Debug only: build once into an EMPTY directory")
    a=p.parse_args()
    if not 1<=a.rows<=512 or min(a.vertices,a.period_ms,a.burst)<1: p.error("positive sizes required; <=512 rows for UAT")
    a.source_hashes={}
    if a.raw:os.environ["FIT_FRAME_TRACE"]="1"
    with tempfile.TemporaryDirectory(prefix="fit-frame-perf-") as wd:
        tmp=Path(wd);out=a.build_cache or tmp
        out.mkdir(exist_ok=True)
        exes=build_variants(a,out)
        results=matrix(a,tmp,exes)
        report={"source":versions(a),"rows":a.rows,"vertices":a.vertices,"periodMs":a.period_ms,"burst":a.burst,
                "runtime":command([a.dotnet,"--version"],stdout=subprocess.PIPE).stdout.strip(),"os":platform.platform(),
                "fixture":"synthetic cylinders; published soft solver, fixed radial support, managed mesh shim; panel worker uses fixture kernel",
                "metrics":"ms; nearest rank. Frame work excludes pacing. First-ready is owner-accessible geometry. No GPU/renderer.",
                "order":list(exes),"sourceFileSha256":a.source_hashes,"results":results}
        if a.output:a.output.write_text(json.dumps(report,indent=2)+"\n")
        else: print(json.dumps(report,indent=2))


if __name__=="__main__": main()
