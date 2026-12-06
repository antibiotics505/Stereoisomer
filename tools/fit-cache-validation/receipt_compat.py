"""Exercise old/new receipt readers, downgrade, no-op writes and real V1 + schema-1 history restoration."""
import argparse
import copy
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile

from migration_frames import pinned
from run import build, roots

HERE=Path(__file__).resolve().parent
PRIOR=("1070cde389925970edeab80b52c786ef33500730","54a4a6de225d9a012ff1f5b8de5957ad77ab1bed")


def make(a,root,name):
    d=root/name;d.mkdir();opt=copy.copy(a)
    if name=="prior":
        opt.core=d/"core";opt.caller=d/"caller"
        pinned(a.core,PRIOR[0],"SharedCore/Source",opt.core)
        pinned(a.caller,PRIOR[1],"Source",opt.caller)
    exe=build(opt,d,name=="uat",previous=name=="schema1")
    src=exe.parents[3]
    shutil.copyfile(HERE/"ReceiptWireCases.cs",src/"ReceiptWireCases.cs")
    project=src/"Runner.csproj"
    project.write_text(project.read_text().replace("<StartupObject>Program<","<StartupObject>ReceiptWireCases<"))
    r=subprocess.run([a.dotnet,"build",project,"-c","Release","--no-restore","-v","quiet","-p:UseSharedCompilation=false"],text=True,capture_output=True)
    if r.returncode:raise RuntimeError(r.stdout+r.stderr)
    return exe


def invoke(a,exe,mode,where):
    r=subprocess.run([a.dotnet,exe,mode,*where],capture_output=True,text=True,timeout=30)
    if r.returncode:raise RuntimeError(f"{mode} failed: {r.stderr} {r.stdout}")
    return json.loads(r.stdout.splitlines()[-1])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("core","caller","output"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");a=p.parse_args()
    result={"prior":PRIOR,"sourceSha256":{n:hashlib.sha256((a.caller/"Source"/n).read_bytes()).hexdigest()
             for n in ("FitStore.cs","FitStore.Legacy.cs")}}
    with tempfile.TemporaryDirectory(prefix="fit-receipt-wire-") as t:
        root=Path(t);ex={n:make(a,root,n) for n in ("candidate","prior","schema1","uat")}
        new=roots(root,"new")
        invoke(a,ex["candidate"],"wires",new);result["wireCases"]=8
        invoke(a,ex["candidate"],"seed",new)
        db,=new[0].rglob("*.sqlite3")
        def watch():
            with closing(sqlite3.connect(db)) as c:
                c.execute("CREATE TABLE observed(t TEXT)")
                for table in ("fits","objects","payloads","state"):
                    for event in ("INSERT","UPDATE","DELETE"):
                        c.execute(f"CREATE TRIGGER watch_{table}_{event} AFTER {event} ON {table} "
                                  f"BEGIN INSERT INTO observed VALUES('{table}'); END")
                c.commit()
        watch()
        second=roots(root,"new-save")[1]
        other=(new[0],second)
        snapshot=invoke(a,ex["candidate"],"inspect",other)
        assert snapshot["visible"]==list(range(8))
        assert snapshot["recent"]==[["Layer"+str(j) for j in range(i,-1,-1)] for i in range(8)]
        prior=invoke(a,ex["prior"],"inspect",other)
        assert prior["visible"]==[5,6,7] and prior["verifiedGeometry"]==8
        invoke(a,ex["prior"],"repeat",other)
        invoke(a,ex["candidate"],"repeat",other)
        assert invoke(a,ex["candidate"],"inspect",other)==snapshot
        with closing(sqlite3.connect(db)) as c:
            assert c.execute("SELECT count(*) FROM observed").fetchone()==(0,)
        result.update(downgrade=prior,upgradeAgain=snapshot,oldAndNewReplayDatabaseChanges=0,
                      replaysRememberedDifferentHistories=True)
        old=roots(root,"old")
        invoke(a,ex["prior"],"seed",old)
        assert invoke(a,ex["candidate"],"inspect",old)==snapshot
        result["oldSourceRowsRead"]=8
        template=roots(root,"predecessors")
        invoke(a,ex["schema1"],"schema1",template)
        sdb,=template[0].rglob("*.sqlite3")
        with closing(sqlite3.connect(sdb)) as c:
            assert c.execute("PRAGMA user_version").fetchone()==(1,)
        invoke(a,ex["uat"],"legacy-seed",template)
        assert len(list(template[1].rglob("ref-*.fit")))==1
        result["restored"]={}
        for mode in ("legacy-one","legacy-bulk"):
            where=roots(root,mode)
            for dst,src in zip(where,template):shutil.copytree(src,dst,dirs_exist_ok=True)
            r=invoke(a,ex["candidate"],mode,where)
            assert r["visible"]==[0] and r["recent"]==[["Layer74","Layer73"]],r
            assert not list(where[1].rglob("*.fit"))
            assert invoke(a,ex["prior"],"legacy-inspect",where)==r
            result["restored"][mode]=dict(r,retiredBeforeReceiptScan=True)
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":main()
