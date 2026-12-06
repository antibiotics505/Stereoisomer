"""Exercise actual previous/current writers, explicit index rollback and full-digest collisions."""
import argparse
import copy
from contextlib import closing
import json
import multiprocessing
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import tempfile

from compact_store_checks import digest
from receipt_compat import make, invoke
from run import roots
from migration_frames import pinned


def layout(path, target):
    tool = Path(__file__).resolve().parents[1]/"fit-cache-maintenance"/"compact_store.py"
    return json.loads(subprocess.check_output([sys.executable,tool,path,"--layout",target],text=True))


def expect_blocked(db, sql, args):
    try:
        db.execute(sql,args)
    except sqlite3.IntegrityError:
        return
    raise ValueError("Duplicate full digest was accepted")


def stop_at_switch(path, target, boundary, signal):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"fit-cache-maintenance"))
    import compact_store
    original=sqlite3.connect
    def observed(*args,**kwargs):
        db=original(*args,**kwargs)
        def trace(statement):
            switch="PRAGMA user_version="+{"prefix":"3","prefix4":"4","full":"2"}[target]
            if statement==(switch if boundary=="before-commit" else "VACUUM"):
                signal.send(True)
                while True:
                    time.sleep(1)
        db.set_trace_callback(trace)
        return db
    sqlite3.connect=observed
    compact_store.compact(path,target)


def interrupt(path,target,boundary,expected):
    rows=digest(path)
    ctx=multiprocessing.get_context("spawn")
    receive,send=ctx.Pipe(duplex=False)
    child=ctx.Process(target=stop_at_switch,args=(path,target,boundary,send))
    child.start()
    try:
        if not receive.poll(30) or receive.recv() is not True:
            raise ValueError("Index conversion never reached the requested interruption")
    finally:
        child.kill();child.join(10)
        receive.close();send.close()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()==(expected,)
    if digest(path)!=rows:
        raise ValueError("Interrupted conversion changed logical bytes")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("core","caller","output"):
        p.add_argument("--"+key,required=True,type=Path)
    p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--width",type=int,choices=(4,8),default=8)
    a=p.parse_args()
    mode,version=("prefix4",4) if a.width==4 else ("prefix",3)
    with tempfile.TemporaryDirectory(prefix="prefix-layout-") as t:
        root=Path(t)
        previous=copy.copy(a)
        previous.core=root/"pinned-core";previous.caller=root/"pinned-caller"
        old_core = ("8c81391c6b752acd5218503ea6b3ccd4cc75ac2a" if version==4 else
                    "bb484c5c511eb3c5daf34ce7e34e992861171f1e")
        old_caller = ("1bef4d63f52ecd6ed9534f2047a4eb0bdb08f8f7" if version==4 else
                      "aad3616c2c5942fbe758f4b494d993c6b77348a8")
        pinned(a.core,old_core,"SharedCore/Source",previous.core)
        pinned(a.caller,old_caller,"Source",previous.caller)
        for label in ("original","current"):
            (root/label).mkdir()
        old=make(previous,root/"original","candidate")
        new=make(a,root/"current","candidate")
        where=roots(root,"fixture")
        invoke(a,old,"seed",where)
        path,=where[0].rglob("fits.sqlite3")
        expected=invoke(a,old,"inspect",where)
        before=digest(path)
        with closing(sqlite3.connect(path)) as db:
            h=db.execute("select hash from objects order by id limit 1").fetchone()[0]
        fake=h[:a.width]+bytes([h[a.width]^255])+h[a.width+1:]
        # Kill before the DDL commit and after the DDL commit in both directions.
        # The reader must see precisely the declared schema at each reopen.
        for target,boundary,expected_version in ((mode,"before-commit",2),(mode,"after-commit",version),
                ("full","before-commit",version),("full","after-commit",2)):
            interrupt(path,target,boundary,expected_version)
        layout(path,mode)
        assert digest(path)==before and invoke(a,new,"inspect",where)==expected
        failed=subprocess.run([a.dotnet,old,"seed",*where],capture_output=True,text=True)
        assert failed.returncode!=0 and digest(path)==before
        with closing(sqlite3.connect(path)) as db:
            plan=[r[-1] for r in db.execute(f"explain query plan select id from objects indexed by object_prefix where substr(hash,1,{a.width})=substr(?1,1,{a.width}) and hash=?1",(h,))]
            assert any("SEARCH" in v and "object_prefix" in v for v in plan)
            # Build an empty generation for actual fresh inserts. Preserve one deliberately
            # wrong, unreferenced checksum in the same prefix bucket as a real future write.
            db.execute("delete from fits");db.execute("delete from payloads");db.execute("delete from objects")
            db.execute("update state set recent=null,recent_hash=null")
            db.execute("insert into objects(id,hash,refs) values(1,?,0)",(fake,))
            db.execute("insert into payloads values(1,?)",(b"collision witness",))
            db.commit()
        invoke(a,new,"seed",where)
        assert invoke(a,new,"inspect",where)==expected
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("select hash,data,refs from objects join payloads using(id) where id=1").fetchone()==(fake,b"collision witness",0)
            assert db.execute(f"select count(*) from objects where substr(hash,1,{a.width})=substr(?,1,{a.width})",(h,)).fetchone()==(2,)
            expect_blocked(db,"insert into objects(hash,refs) values(?,0)",(h,))
            expect_blocked(db,"update objects set hash=? where id=1",(h,))
            db.execute("delete from objects where id=1");db.execute("delete from payloads where id=1");db.commit()
        invoke(a,new,"prefix-geometry-write",where)
        seeded=digest(path)
        invoke(a,new,"prefix-geometry-write",where)
        assert digest(path)==seeded
        invoke(a,new,"cancel-during-publication",where)
        assert digest(path)==seeded
        invoke(a,new,"repeat",where)
        assert digest(path)==seeded
        if version==4:
            # Downgrade directly on the same object catalogue, then upgrade again.
            for target,boundary,expected_version in (("prefix","before-commit",4),("prefix","after-commit",3)):
                interrupt(path,target,boundary,expected_version)
            invoke(a,old,"prefix-geometry-read",where)
            invoke(a,old,"repeat",where)
            assert digest(path)==seeded
            layout(path,mode)
            assert digest(path)==seeded
        restored=layout(path,"full")
        invoke(a,old,"prefix-geometry-read",where)
        assert digest(path)==seeded and invoke(a,old,"inspect",where)==expected
        invoke(a,old,"repeat",where)
        assert digest(path)==seeded
        # Prove an actual new previous-writer insertion after downgrading, not just a no-op.
        with closing(sqlite3.connect(path)) as db:
            db.execute("delete from fits");db.execute("delete from payloads");db.execute("delete from objects")
            db.execute("update state set recent=null,recent_hash=null");db.commit()
        invoke(a,old,"seed",where)
        assert invoke(a,new,"inspect",where)==expected
        a.output.write_text(json.dumps(dict(verifiedGeometry=expected["verifiedGeometry"],freshWritesPerWriter=8,geometryCASRows=2,
            cancelledWriteRolledBack=True,interruptedTransitions=(6 if version==4 else 4),allReceiptHistoriesEqual=True,previousDeclinedV3=(version==3),declinedSchema=version,exactDuplicateChangedRows=0,
            prefixCollisionSeparated=True,duplicateFullInsertRejected=True,duplicateFullUpdateRejected=True,
            queryPlan=plan,restoredSchema=restored["schema"]),indent=2)+"\n")


if __name__=="__main__":
    main()
