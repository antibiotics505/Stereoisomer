#!/usr/bin/env python3
"""Test genuine SQLITE_BUSY on an empty process's first read, with or without a verified prior epoch."""
import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

import frames
import run

HERE = Path(__file__).resolve().parent


def replace(path, old, new):
    s = path.read_text()
    if s.count(old) != 1:
        raise RuntimeError(f"Expected one {old} in {path.name}")
    path.write_text(s.replace(old, new))


def build(args, tmp):
    exe = run.build(args, tmp, frames=True)
    src = exe.parents[3]
    shutil.copy2(HERE / "BootstrapProbe.cs", src)
    f = src / "FramePerf.cs"
    replace(f, "var store=currentStore=ClothingFitCache59.Store;",
            "var store=currentStore=ClothingFitCache59.Store; if(BootstrapProbe.Start(store,mode))return 0;")
    replace(f, "visible[id]=true;count++;", "BootstrapProbe.Ready();visible[id]=true;count++;")
    replace(f, "frameCost.Add(now-frameStart);", "BootstrapProbe.Frame(frame);frameCost.Add(now-frameStart);")
    sq = src / "FitSqlite.cs"
    old = "if ((status & 255) is 5 or 6) throw new Contracts.FitCacheBusyException(detail);"
    replace(sq, old, old.replace("throw", "{ global::BootstrapProbe.Busy(status);throw") + " }")
    run.command([args.dotnet,"build",src/"Runner.csproj","-c","Release","--no-restore","-v","quiet"])
    return exe


def wait(path, proc):
    deadline = time.monotonic() + 12
    while not path.exists():
        if proc.poll() is not None:
            raise RuntimeError(f"{path.name} absent; exited {proc.returncode}: {proc.stderr.read()}")
        if time.monotonic() >= deadline:
            raise TimeoutError(str(path))
        time.sleep(.001)


def test(args, exe, tmp, mode, known, clear, expected, short=False, exact=False):
    where = run.roots(tmp, f"{mode}-{known}-{clear}-{short}-{exact}")
    # A verified wrong occupant in the very same address: legacy shape request
    # vs deformed sheet, or sheet format vs panel. The fixture generates them independently.
    # Exercise a real positive epoch for known hints, and genesis zero for the
    # unobserved case (guessing zero there would pass the SQL write guard).
    initial_epoch=int(known)
    if initial_epoch:
        run.command(frames.argv(args,exe,"clear-peer",where))
    seeded = frames.process(args,exe,mode if exact else "sheet",where)
    if mode=="sheet-contact" and not exact and seeded["digest"]==expected:
        raise RuntimeError("Contact geometry negative does not discriminate")
    db, = where[0].rglob("*.sqlite3")
    control = where[0].parent / "witness"
    control.mkdir()
    if known: (control/"observe-epoch").touch()
    if clear or short: (control/"gate-busy").touch()
    env = dict(os.environ,FIT_FIRST_BUSY_CONTROL=str(control))
    worker = subprocess.Popen(frames.argv(args,exe,mode,where),env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        wait(control/"armed",worker)
        if known: assert int((control/"epoch").read_text())==initial_epoch
        with closing(sqlite3.connect(db,isolation_level=None,timeout=3)) as locker:
            assert locker.execute("PRAGMA journal_mode=DELETE").fetchone()==("delete",)
            oldkey, = locker.execute("SELECT hex(k) FROM fits").fetchone()
            locker.execute("BEGIN EXCLUSIVE")
            (control/"submit").touch()
            wait(control/"busy",worker)
            busy = int((control/"busy").read_text())
            if (busy & 255) not in (5,6): raise RuntimeError(f"Not SQLITE_BUSY/LOCKED: {busy}")
            if clear or short:
                # Keep the first real failure suspended on its worker. Prove the
                # game owner can pump independently, then advance the epoch via the public API.
                wait(control/"pumped",worker)
                locker.rollback()
                if clear: run.command(frames.argv(args,exe,"clear-peer",where))
                (control/"release-probe").touch()
            else:
                # Keep the EXCLUSIVE lock continuously until the current inputs are
                # repainted. No successful database observation can occur in this interval.
                wait(control/"visible",worker)
                locker.rollback()
        out, err = worker.communicate(timeout=30)
        if worker.returncode: raise RuntimeError(err)
        row=json.loads(out.strip().splitlines()[-1])
        with closing(sqlite3.connect(db)) as c:
            epoch,=c.execute("SELECT epoch FROM state").fetchone()
            records=c.execute("SELECT hex(k) FROM fits").fetchall()
            assert c.execute("PRAGMA integrity_check").fetchone()==("ok",)
        assert row["count"]==1 and row["digest"]==expected and row["diskHits"]==int(exact)
        queue=row["finalQueue"]
        if clear:
            assert epoch==initial_epoch+1 and not records, "older request resurrected after public clear"
            assert queue["Saved"]==0 and queue["MissingEpochWrites"]==int(not known)
            if known: assert queue["Cancelled"]==1, "a real old epoch was not transactionally fenced"
        elif exact:
            assert records==[(oldkey,)] and epoch==initial_epoch and row["solved"]==0
            assert queue["Saved"]==0 and queue["MissingEpochWrites"]==0
        elif known or short:
            assert epoch==initial_epoch
            assert len(records)==1 and records[0][0]!=oldkey and queue["Saved"]==1, "verified guarded write did not recover"
            reopened=frames.process(args,exe,mode,where)
            assert reopened["diskHits"]==1 and reopened["committedThisPhase"]==0 and reopened["digest"]==expected
            assert queue["MissingEpochWrites"]==0
        else:
            assert records==[(oldkey,)] and queue["MissingEpochWrites"]==1, "unknown epoch write was guessed or hidden"
        return dict(known=known,initialEpoch=initial_epoch,clear=clear,short=short,exact=exact,
                    diskHits=row["diskHits"],solves=row["solved"],busyExtended=busy,firstVisibleMs=row["firstReadyMs"],
                    ownerFrames=row["frames"],digest=row["digest"],epoch=epoch,rows=len(records),
                    missingEpoch=queue["MissingEpochWrites"],saved=queue["Saved"],cancelled=queue["Cancelled"])
    finally:
        (control/"release-probe").touch()
        if worker.poll() is None:
            worker.kill()
            worker.wait()

def cancelled(args,exe,tmp):
    where=run.roots(tmp,"cancel-busy")
    frames.process(args,exe,"sheet-contact",where)
    db,=where[0].rglob("*.sqlite3")
    control=where[0].parent/"witness";control.mkdir()
    (control/"gate-busy").touch()
    with closing(sqlite3.connect(db,isolation_level=None)) as locker:
        assert locker.execute("PRAGMA journal_mode=DELETE").fetchone()==("delete",)
        before=locker.execute("SELECT addr,k FROM fits").fetchall()
        locker.execute("BEGIN EXCLUSIVE")
        env=dict(os.environ,FIT_FIRST_BUSY_CONTROL=str(control))
        with subprocess.Popen(frames.argv(args,exe,"cancel-probe",where),env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as worker:
            try:
                wait(control/"armed",worker);(control/"submit").touch()
                wait(control/"token-cancelled",worker)
                locker.rollback()
                (control/"release-probe").touch()
                _,err=worker.communicate(timeout=15)
                assert worker.returncode==0,err
                assert (control/"cancel-observed").exists()
            finally:
                (control/"release-probe").touch()
                if worker.poll() is None:worker.kill()
        assert before==locker.execute("SELECT addr,k FROM fits").fetchall()
    return {"cancelObserved":True,"unchangedRows":len(before)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",type=Path,default=HERE.parents[1]);p.add_argument("--caller",type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();a.rows=1;a.vertices=256;a.period_ms=4;a.burst=1;a.source_hashes={}
    with tempfile.TemporaryDirectory(prefix="fit-first-busy-") as d:
        tmp=Path(d);exe=build(a,tmp);results={}
        for mode in ("sheet-contact","panel-live"):
            normal=frames.process(a,exe,mode,run.roots(tmp,mode+"-cold"))
            results[mode]=[test(a,exe,tmp,mode,known,clear,normal["digest"]) for known in (False,True) for clear in (False,True)]
            results[mode].extend(test(a,exe,tmp,mode,known,False,normal["digest"],short=True,exact=exact)
                                 for known in (False,True) for exact in (False,True))
        results["cancelDuringBusy"]=cancelled(a,exe,tmp)
    a.output.write_text(json.dumps(dict(sourceHashes=a.source_hashes,fixture="managed game owner with real platform SQLite; actual rollback-journal exclusive lock",results=results),indent=2)+"\n")


if __name__=="__main__":
    main()
