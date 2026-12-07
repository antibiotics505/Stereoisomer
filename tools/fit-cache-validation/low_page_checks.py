"""Linux process-loss, authentication and production replay checks on small copied fit stores."""
import argparse
from contextlib import closing
import hashlib
from itertools import zip_longest
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

from installed_verify import snapshot, stopped_state
from outfit_scale import address
from scale_compare import compare, connect
from run import build
from storage_corpus import build_entry

HERE = Path(__file__).resolve().parent
# Only fresh sacrificial files created by fresh() below reach this child operation.
RESIZE = """import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from page_size_fixture import resize_private_copy
print(json.dumps(resize_private_copy(Path(sys.argv[2]),int(sys.argv[3]))))
"""


def layout(path, *, stopped_source=False):
    if stopped_source:
        stopped_state(path)
    uri=path.as_uri()+"?mode=ro&immutable=1" if stopped_source else path
    with closing(sqlite3.connect(uri,uri=stopped_source)) as db:
        mode=db.execute("pragma journal_mode").fetchone()[0]
        if stopped_source:
            with path.open("rb") as file:
                header=file.read(20)
            if header[18:20] not in (b"\x01\x01", b"\x02\x02"):
                raise ValueError("Unexpected SQLite journal format in stopped source")
            mode="wal" if header[18]==2 else "delete"
        return dict(pageSize=db.execute("pragma page_size").fetchone()[0],
                    journalMode=mode,
                    quickCheck=db.execute("pragma quick_check").fetchone()[0])


def data_cases(dst, manifest, rows):
    dst.mkdir(parents=True)
    (dst/"blobs").mkdir()
    for r in rows:
        for field in ("body","source"):
            rel=Path(r[field])
            if rel.parent!=Path("blobs") or rel.suffix!=".bin":
                raise ValueError("Invalid corpus file")
            shutil.copyfile(manifest.parent/rel,dst/rel)
    (dst/"manifest.json").write_text(json.dumps({"rows":rows}))


def read(a, path, mode, cases, count, *, deliberately_wrong=False):
    # Separate save roots for the writer and every fresh reader, with a common install.
    save=a.work.resolve()/f"save-{a.save_sequence}"
    a.save_sequence+=1
    env=dict(os.environ,FIT_REPLAY_SAVE_ROOT=str(save))
    p=subprocess.run([a.dotnet,a.runner,path.parents[2],mode,cases],env=env,
                     capture_output=True,text=True)
    if deliberately_wrong:
        if p.returncode==0 or "Unexpected fit hit on denied identity" not in p.stderr:
            raise RuntimeError("Healthy row accepted a requirement to deny access: "+p.stderr)
    elif p.returncode or p.stdout.strip().splitlines()[-1]!=str(count):
        raise RuntimeError("Public provider failed "+mode+": "+p.stderr)


def raw_tables(old,new):
    """Compare stored fields before any V5 template expansion and validate SQLite index contents."""
    with closing(connect(old)) as left, closing(connect(new)) as right:
        ddl="select type,name,tbl_name,sql from sqlite_schema order by type,name"
        if list(left.execute(ddl))!=list(right.execute(ddl)):
            raise ValueError("Logical DDL or digest-index guards changed")
        indexed=right.execute("pragma integrity_check").fetchall()
        if indexed!=[("ok",)]:
            raise ValueError(f"SQLite index or page integrity failed: {indexed[:3]}")
        tables=dict(state="id",objects="id",payloads="id",fits="addr")
        if left.execute("pragma user_version").fetchone()==(5,):
            tables["fit_templates"]="id"
        counts={}
        for table,key in tables.items():
            sql=f"select * from {table} order by {key}"
            count=0
            for a,b in zip_longest(left.execute(sql),right.execute(sql)):
                if a!=b:
                    raise ValueError(f"Raw stored {table} record {count+1} differs")
                count+=1
            counts[table]=count
        classes=dict(right.execute("select typeof(k),count(*) from fits group by typeof(k)"))
        return dict(exactRawRows=counts,storedKeyClasses=classes,ddlEqual=True,integrityAndIndexes=True)


def stop_while_rewriting(command, path):
    offsets=(8192,131072,1048576)
    with path.open("rb") as src:
        data=[os.pread(src.fileno(),64,o) for o in offsets]
        child=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        journal=Path(str(path)+"-journal")
        observed=None
        while child.poll() is None:
            try:
                length=journal.stat().st_size
                if length>=16384:
                    for o,original in zip(offsets,data):
                        if os.pread(src.fileno(),64,o)!=original:
                            child.kill()
                            observed=dict(rollbackJournalBytes=length,changedMainFileOffset=o)
                            break
            except FileNotFoundError:
                pass
            if observed is not None:
                break
            time.sleep(.0002)
        _,err=child.communicate()
    if observed is None or child.returncode!=-signal.SIGKILL:
        raise RuntimeError("Process did not stop during a witnessed main-file write: "+err.decode())
    return observed


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("store","manifest","output","work"):
        parser.add_argument("--"+name,type=Path,required=True)
    for name in ("core","caller","runner"):
        parser.add_argument("--"+name,type=Path)
    parser.add_argument("--dotnet",default="dotnet")
    parser.add_argument("--page-size",type=int,required=True)
    a=parser.parse_args()
    source=a.store.resolve(strict=True)
    a.work.mkdir(parents=True,exist_ok=False)
    a.save_sequence=0
    a.work=a.work.resolve(strict=True)
    if a.runner:
        a.runner=a.runner.resolve(strict=True)
    elif a.core and a.caller:
        a.core=a.core.resolve();a.caller=a.caller.resolve()
        runner_dir=a.work/"reader-build"
        runner_dir.mkdir()
        a.runner=build(a,runner_dir)
        build_entry(a,a.runner,"CorpusReplay")
    else:
        parser.error("Supply both source checkouts or a previously built CorpusReplay runner")
    manifest=a.manifest.resolve(strict=True)
    cases=json.loads(manifest.read_text())["rows"]
    report={"providerAssemblySha256":hashlib.sha256(a.runner.read_bytes()).hexdigest(),
            "source":layout(source,stopped_source=True),"rows":len(cases),"requested":a.page_size}
    if report["source"]["pageSize"]==a.page_size:
        raise ValueError("Point at a differently sized source for the interruption check")
    def fresh(n):
        p=a.work/n/"install/ClothingFitCache59"
        p.mkdir(parents=True)
        snapshot(source,p)
        return p/"fits.sqlite3"
    def command(p,prelude=""):
        return [sys.executable,"-c",prelude+RESIZE,HERE,p,str(a.page_size)]
    def compact(p):
        result=json.loads(subprocess.check_output(command(p),text=True))
        if layout(p)!={"pageSize":a.page_size,"journalMode":"wal","quickCheck":"ok"}:
            raise ValueError("Successful or retried page conversion did not restore the game's WAL configuration")
        return result

    after=fresh("complete")
    report["complete"]=compact(after)
    report["completeLogical"]=compare(source,after)
    report["completeRaw"]=raw_tables(source,after)
    read(a,after,"read-packets",manifest.parent,len(cases))
    report["completeProviderRows"]=len(cases)
    for label in ("reader","writer"):
        p=fresh(label)
        with closing(sqlite3.connect(p)) as held:
            held.execute("begin" if label=="reader" else "begin immediate")
            held.execute("select epoch from state").fetchone()
            bad=subprocess.run(command(p),capture_output=True,text=True)
            if bad.returncode==0 or "locked" not in bad.stderr:
                raise ValueError("Locked input was not rejected")
            held.rollback()
        report[label+"Refused"]=layout(p)==report["source"] and compare(source,p)["allPacketBytesEqual"]
        if not report[label+"Refused"]:
            raise ValueError("Locked input changed")

    for label in ("physicalRewrite","afterCommitBeforeWal"):
        p=fresh(label)
        if label=="physicalRewrite":
            state=stop_while_rewriting(command(p),p)
        else:
            # Terminate at the actual restoring SQL call, after SQLite has committed VACUUM.
            code="""import os,signal,sqlite3
original=sqlite3.connect
def opener(*a,**kw):
    db=original(*a,**kw)
    def trap(sql):
        if ''.join(sql.lower().split())=='pragmajournal_mode=wal':os.kill(os.getpid(),signal.SIGKILL)
    db.set_trace_callback(trap)
    return db
sqlite3.connect=opener
"""
            lost=subprocess.run(command(p,code),capture_output=True)
            if lost.returncode != -signal.SIGKILL:
                raise RuntimeError("Expected process loss before WAL transition: "+lost.stderr.decode())
            state=dict(boundary="Terminated at journal_mode=WAL SQL entry, following a committed VACUUM")
        # Production reads claim the first open after interruption. No earlier SQLite salvage.
        read(a,p,"read-packets",manifest.parent,len(cases))
        state["firstProviderReadRows"]=len(cases)
        state["afterFirstRead"]=layout(p)
        state["allOldPacketsBeforeRetry"]=compare(source,p)["allPacketBytesEqual"]
        state["retry"]=compact(p)
        state["allOldPacketsAfterRetry"]=compare(source,p)["allPacketBytesEqual"]
        state["retryLayout"]=layout(p)
        report[label]=state
    # A physical tail truncation on a throwaway completed copy must be rejected at open/check.
    p=fresh("truncated")
    compact(p)
    with p.open("r+b") as file:
        file.truncate(file.seek(0,2)-a.page_size*2)
    before=hashlib.sha256(p.read_bytes()).digest()
    broken=subprocess.run(command(p),capture_output=True,text=True)
    if not broken.returncode or hashlib.sha256(p.read_bytes()).digest()!=before:
        raise ValueError("Truncated database accepted or silently rewritten")
    report["truncated"]={"rejected":True,"mainFileUnchanged":True,"error":broken.stderr.splitlines()[-1]}
    # Pair-level authentication rejects substitution of a valid record's stamp.
    if set(report["completeRaw"]["storedKeyClasses"])=={"blob","integer"}:
        with closing(connect(after)) as db:
            by_kind={k:db.execute("select addr from fits where typeof(k)=? order by addr limit 1",
                                  (k,)).fetchone()[0][1:].hex().upper() for k in ("blob","integer")}
        selected=[next(r for r in cases if r["slotId"]==slot) for slot in by_kind.values()]
    else:
        selected=[next(r for r in cases if r["format"]==n) for n in (5,15)]
    not_affected=[r for r in cases if r not in selected][:1]
    refused=a.work/"denied";data_cases(refused,manifest,selected)
    intact=a.work/"intact";data_cases(intact,manifest,not_affected)
    read(a,after,"bad-stamp",refused,0,deliberately_wrong=True)
    with closing(sqlite3.connect(after)) as db:
        ids=[b"\1"+bytes.fromhex(r["slotId"]) for r in selected]
        stamps=[db.execute("select stamp from fits where addr=?",(i,)).fetchone()[0] for i in ids]
        if stamps[0]==stamps[1]:raise ValueError("Invalid swap control")
        db.executemany("update fits set stamp=? where addr=?",zip(reversed(stamps),ids));db.commit()
    read(a,after,"bad-stamp",refused,len(selected))
    read(a,after,"read-packets",intact,len(not_affected))
    report["authentication"]={"validStampSwapsRefused":2,"untouchedRowsChecked":1,"healthyDenialControlFailed":True}
    # A new admissible slot can still publish and reopen at the requested page size.
    target=a.work/"physicalRewrite/install/ClothingFitCache59/fits.sqlite3"
    new=dict(selected[0]);new["context"]+="/page-replay"
    new["slotId"]=address(new["shape"],"\n".join(new["outfit"]),new["target"],new["context"],new["index"])[1:].hex().upper()
    new["key"]=hashlib.sha256(b"page-replay"+bytes.fromhex(new["key"])).hexdigest().upper()
    next_save=a.work/"publication";data_cases(next_save,manifest,[new])
    read(a,target,"seed-snapshot",next_save,1);read(a,target,"read-packets",next_save,1)
    with closing(sqlite3.connect(target)) as db:
        if db.execute("select count(*) from fits").fetchone()[0]!=len(cases)+1:raise ValueError("New row missing")
    read(a,target,"read-packets",manifest.parent,len(cases))
    report["postRecoveryPublication"]={"firstWrite":1,"newRowReopened":1,"allOriginalRowsReopened":len(cases),"layout":layout(target)}
    a.output.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    main()
