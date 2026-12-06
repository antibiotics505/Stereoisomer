"""Check the standalone compactor on copies of one stopped public-solver store."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import tempfile

import installed_verify
import receipt_compat
from run import roots


def digest(dbpath):
    with closing(sqlite3.connect(dbpath.as_uri()+"?mode=ro", uri=True)) as db:
        tables = {}
        for name,key in (("state","id"),("objects","id"),("payloads","id"),("fits","addr")):
            h = hashlib.sha256()
            count = 0
            for row in db.execute(f"SELECT * FROM {name} ORDER BY {key}"):
                for value in row:
                    if value is None:
                        h.update(b"N")
                    elif isinstance(value,int):
                        h.update(b"I"+value.to_bytes(8,"big",signed=True))
                    elif isinstance(value,bytes):
                        h.update(b"B"+len(value).to_bytes(8,"big")+value)
                    else:
                        raise ValueError("Unexpected stored type")
                count += 1
            tables[name] = [count,h.hexdigest()]
        return tables


def allocations(folder, pid):
    # Include open, unlinked SQLite scratch files as well as the named WAL/SHM.
    # This lower bound samples allocation, not a continuous or guaranteed peak.
    seen = {}
    temp = 0
    for path in folder.iterdir():
        try:
            stat = path.stat()
            seen[(stat.st_dev,stat.st_ino)] = stat.st_blocks*512
        except FileNotFoundError:
            pass
    handles = Path(f"/proc/{pid}/fd")
    if handles.exists():
        for path in handles.glob("*"):
            try:
                if not os.readlink(path).startswith(str(folder)+os.sep):
                    continue
                stat = path.stat()
                key = (stat.st_dev,stat.st_ino)
                if key not in seen:
                    temp += stat.st_blocks*512
                    seen[key] = stat.st_blocks*512
            except (FileNotFoundError, PermissionError):
                pass
    return sum(seen.values()),temp


def run(tool, source, root, phase):
    folder = root/phase/"ClothingFitCache59"
    folder.mkdir(parents=True)
    db = folder/"fits.sqlite3"
    installed_verify.snapshot(source,folder)
    if phase=="wrong-app":
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("PRAGMA application_id=42")
    expected = digest(db)
    owner = None
    if phase in ("busy", "reader-busy"):
        owner = sqlite3.connect(db)
        owner.execute("BEGIN IMMEDIATE" if phase=="busy" else "BEGIN")
        owner.execute("SELECT epoch FROM state").fetchone()
    peak = unlinked = 0
    killed = False
    try:
        command = [sys.executable,tool,db]
        if phase=="prefix":
            command.extend(("--layout","prefix"))
        proc = subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        while proc.poll() is None:
            alloc,temporary = allocations(folder,proc.pid)
            peak=max(peak,alloc);unlinked=max(unlinked,temporary)
            wal = Path(str(db)+"-wal")
            if phase=="interrupt" and not killed and wal.exists() and wal.stat().st_size>=16384:
                proc.kill()
                killed = True
            time.sleep(.001)
        out,err = proc.communicate()
    finally:
        if owner is not None:
            owner.rollback();owner.close()
    if killed != (phase=="interrupt") or (proc.returncode!=0) != (phase in ("busy","reader-busy","interrupt","wrong-app")):
        raise RuntimeError((phase,proc.returncode,killed,out,err))
    if digest(db)!=expected:
        raise ValueError("Logical rows changed")
    resumed=None
    if killed:
        resumed=json.loads(subprocess.check_output([sys.executable,tool,db],text=True))
        if digest(db)!=expected:
            raise ValueError("Interrupted compaction did not recover")
    result=dict(phase=phase,killedAfterWalWrite=killed,exitCode=proc.returncode,
                result=json.loads(out) if out else None, lastError=err.splitlines()[-1] if err else None,
                exactRows=expected, resumed=resumed, sampledPeakAllocatedBytes=peak,
                sampledOpenUnlinkedPeakAllocatedBytes=unlinked)
    shutil.rmtree(folder.parent)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("store","work","output","core","caller"):
        p.add_argument("--"+key,required=True,type=Path)
    p.add_argument("--dotnet",default="dotnet")
    a=p.parse_args();a.work.mkdir(parents=True,exist_ok=True)
    source=a.store.resolve(strict=True)
    tool=Path(__file__).resolve().parents[1]/"fit-cache-maintenance"/"compact_store.py"
    observations=[]
    for phase in ("complete","prefix","busy","reader-busy","wrong-app","interrupt"):
        observations.append(run(tool,source,a.work.resolve(),phase))
        a.output.write_text(json.dumps(observations,indent=2)+"\n")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        exe=receipt_compat.make(a,root,"schema1")
        where=roots(root,"historical-install")
        receipt_compat.invoke(a,exe,"schema1",where)
        old,=where[0].rglob("fits.sqlite3")
        with closing(sqlite3.connect(old)) as db:
            assert db.execute("PRAGMA user_version").fetchone()==(1,)
        before=digest(old)
        old_result=receipt_compat.invoke(a,exe,"legacy-inspect",where)
        report=json.loads(subprocess.check_output([sys.executable,tool,old],text=True))
        assert digest(old)==before and receipt_compat.invoke(a,exe,"legacy-inspect",where)==old_result
        observations.append(dict(phase="schema1",result=report,exactRows=before,oldReader=old_result))
        a.output.write_text(json.dumps(observations,indent=2)+"\n")
