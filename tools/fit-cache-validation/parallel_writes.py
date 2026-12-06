"""Validate public writes when their duplicate read is busy, separately from a busy publishing transaction."""
import argparse
import copy
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

import migration_frames
import run

HOOK = """
internal static class PublicWriteWitness {
    public static readonly CancellationTokenSource Source=new();
    static int first;
    public static void AfterMiss(){
        string? dir=Environment.GetEnvironmentVariable("FIT_PUBLIC_WRITE_POST");
        if(dir==null)return;
        File.WriteAllText(Path.Combine(dir,"miss"),"");
        Wait(dir,"prepared");
    }
    public static void Busy(){
        string? dir=Environment.GetEnvironmentVariable("FIT_PUBLIC_WRITE_GATE");
        if(dir==null||Interlocked.Exchange(ref first,1)!=0)return;
        File.WriteAllText(Path.Combine(dir,"busy"),"");
        Wait(dir,"release");
        if(File.Exists(Path.Combine(dir,"cancel")))Source.Cancel();
    }
    public static void Wait(string dir,string file){
        var t=System.Diagnostics.Stopwatch.StartNew();
        while(!File.Exists(Path.Combine(dir,file))&&t.Elapsed.TotalSeconds<8)Thread.Sleep(1);
        if(!File.Exists(Path.Combine(dir,file)))throw new TimeoutException(file);
    }
}
"""
CASES = """
            case "co-clear":store.Clear();break;
            case "co-peer":
                Check(store.Write(Key(1),Output(variants),vertices,store.Epoch,default,Receipt(1)),"peer write");
                break;
            case "co-verify-peer":
                Exact(store.Read(Key(1),vertices,store.Epoch,Receipt(1).Slot),Output(variants));
                break;
            case "co-write":{
                var publicEpoch=store.Epoch;
                var dir=Environment.GetEnvironmentVariable("FIT_PUBLIC_WRITE_GATE")!;
                File.WriteAllText(Path.Combine(dir,"armed"),publicEpoch.ToString());
                PublicWriteWitness.Wait(dir,"go");
                bool accepted=false,cancelled=false;
                try{accepted=store.Write(Key(rows),Output(0),vertices,publicEpoch,PublicWriteWitness.Source.Token,Receipt(rows));}
                catch(OperationCanceledException){cancelled=true;}
                Console.WriteLine(JsonSerializer.Serialize(new{accepted,cancelled,store.Commits,store.Failures,store.Suppressed}));
                break;
            }
            case "co-natural":{
                var dir=Path.GetDirectoryName(install)!;
                File.WriteAllText(Path.Combine(dir,"armed-"+Environment.ProcessId),"");
                PublicWriteWitness.Wait(dir,"go");
                var failed=new List<int>();
                int first=int.Parse(Environment.GetEnvironmentVariable("FIT_PUBLIC_WRITE_OFFSET")!);
                long writeEpoch=store.Epoch;
                for(int i=first;i<first+rows;i++){
                    if(!store.Write(Key(i),Output(0),vertices,writeEpoch,default,Receipt(i))){failed.Add(i);break;}
                }
                Console.WriteLine(JsonSerializer.Serialize(new{first,failed,store.Commits,store.Failures,store.Suppressed}));
                break;
            }
"""


def stage(a, root, version):
    folder=root/version;folder.mkdir()
    options=copy.copy(a)
    if version=="batched":
        options.core,options.caller=folder/"core",folder/"caller"
        for repo,destination,sub,sha in zip((a.core,a.caller),(options.core,options.caller),
                ("SharedCore/Source","Source"),migration_frames.PINS["batched"]):
            migration_frames.pinned(repo,sha,sub,destination)
    exe=run.build(options,folder);src=exe.parents[3]
    f=src/"Program.cs"
    migration_frames.change(f,'case "bench":',CASES+'case "bench":')
    (src/"PublicWriteWitness.cs").write_text(HOOK)
    production=src/"FitStore.cs"
    marker="var payload=encode();" if "var payload=encode();" in production.read_text() else "var packed=FitPayloadCodecV2.Pack(encode(),source());"
    migration_frames.change(production,marker,"global::PublicWriteWitness.AfterMiss();"+marker)
    sql=src/"FitSqlite.cs"
    marker='if ((status & 255) is 5 or 6) throw new Contracts.FitCacheBusyException(detail);'
    migration_frames.change(sql,marker,marker.replace("throw new","{global::PublicWriteWitness.Busy();throw new")+'}')
    built=subprocess.run([a.dotnet,"build",src/"Runner.csproj","-c","Release","--no-restore","-v","quiet",
                 "-p:UseSharedCompilation=false"],text=True,capture_output=True)
    if built.returncode:
        raise RuntimeError("\n".join(s for s in built.stdout.splitlines() if "error " in s))
    return exe


def await_file(path, child):
    end=time.monotonic()+10
    while not path.exists():
        if child.poll() is not None or time.monotonic()>end:raise RuntimeError("Missing real lock witness "+str(path))
        time.sleep(.001)


def forced(a,root,exe,version,mode):
    where=run.roots(root,version+"-"+mode);control=where[0].parent
    run.run(a,exe,"seed",where)
    db,=where[0].rglob("*.sqlite3")
    row=0 if mode=="same" else 1
    cmd=run.invoke(a,exe,"co-write",where,rows=row)
    p=subprocess.Popen(cmd,env=dict(os.environ,FIT_PUBLIC_WRITE_GATE=str(control)),
                       stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        await_file(control/"armed",p)
        with closing(sqlite3.connect(db,isolation_level=None)) as locker:
            locker.execute("PRAGMA locking_mode=EXCLUSIVE");locker.execute("BEGIN EXCLUSIVE")
            (control/"go").touch();await_file(control/"busy",p)
            if mode=="hold":
                (control/"release").touch();p.wait(timeout=12)
            locker.execute("ROLLBACK")
        if mode=="stale":run.run(a,exe,"co-clear",where)
        if mode=="cancel":(control/"cancel").touch()
        (control/"release").touch(exist_ok=True)
        out,err=p.communicate(timeout=12)
        if p.returncode:raise RuntimeError(err)
    finally:
        if p.poll() is None:p.kill();p.wait()
    outcome=json.loads(out);state=run.catalog_state(where)
    successful=version=="candidate" and mode in ("same","distinct")
    expected=0 if mode=="stale" else 1+int(successful and mode=="distinct")
    if outcome['accepted']!=successful or state['fits']!=expected:
        raise RuntimeError(f"{version}/{mode} wrong write acknowledgement or rows: {outcome}, {state}")
    if expected:run.run(a,exe,"bench",where,rows=expected)
    # A held lock returned false with zero unauthenticated/uncommitted new rows.
    # In another process after releasing that real lock, the rejected write can commit.
    if mode=="hold":
        run.run(a,exe,"seed",where,rows=2)
        run.run(a,exe,"bench",where,rows=2)
    return dict(outcome=outcome,installedRows=state['fits'],verifiedBeforeRetry=expected,
                verifiedAfterLockRelease=2 if mode=="hold" else None)


def natural(a,root,exe,name,disjoint):
    where=run.roots(root,name);control=where[0].parent;n=a.rows
    children=[]
    try:
        for first in (0, n if disjoint else 0):
            children.append(subprocess.Popen(run.invoke(a,exe,"co-natural",where,rows=n),
                env=dict(os.environ,FIT_PUBLIC_WRITE_OFFSET=str(first)),text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE))
        end=time.monotonic()+10
        while len(list(control.glob("armed-*")))!=2 and time.monotonic()<end:time.sleep(.002)
        if len(list(control.glob("armed-*")))!=2:raise TimeoutError("Two public writers did not start")
        (control/"go").touch()
        rows=[]
        for child in children:
            output,err=child.communicate(timeout=25)
            if child.returncode:raise RuntimeError(err)
            rows.append(json.loads(output))
    finally:
        for child in children:
            if child.poll() is None:child.kill();child.wait()
    wanted=2*n if disjoint else n
    before=run.catalog_state(where)
    acknowledged=set()
    for row in rows:
        end=row["failed"][0] if row["failed"] else row["first"]+n
        acknowledged.update(range(row["first"],end))
    db,=where[0].rglob("*.sqlite3")
    with run.connection(db) as connection:
        actual={record[0] for record in connection.execute("SELECT coalesce(k,substr(addr,2)) FROM fits")}
    expected={hashlib.sha256(f"key/{i}/0".encode()).digest() for i in acknowledged}
    if actual!=expected:raise RuntimeError("A public writer acknowledgement disagrees with the closed store")
    # All first-attempt failures remain observable. Replay the complete independent
    # set after contention ends, then reopen and verify each exact resulting mesh.
    retry=run.run(a,exe,"seed",where,rows=wanted,data=True)
    run.run(a,exe,"bench",where,rows=wanted)
    final=run.catalog_state(where)
    if final['fits']!=wanted or final['geometryBlobs']!=1 or retry['writes']!=wanted-before['fits']:
        raise RuntimeError(f"Concurrent retries lost or duplicated rows: {before}, {retry}, {final}")
    return dict(writers=rows,initialRows=before["fits"],acknowledgedKeys=len(acknowledged),
                newWritesOnReplay=retry["writes"],final=final,verified=wanted)


def postpublish(a, root, exe, version, mode):
    where=run.roots(root,version+"-post-"+mode)
    control=where[0].parent
    run.run(a,exe,"seed",where)
    db,=where[0].rglob("*.sqlite3")
    written_variant=99 if mode=="different" else 0
    p=subprocess.Popen(run.invoke(a,exe,"co-write",where,rows=1),
        env=dict(os.environ,FIT_PUBLIC_WRITE_GATE=str(control),FIT_PUBLIC_WRITE_POST=str(control)),
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        await_file(control/"armed",p)
        (control/"go").touch()
        await_file(control/"miss",p)
        if mode=="stale":run.run(a,exe,"co-clear",where)
        run.run(a,exe,"co-peer",where,variants=written_variant)
        # A WAL writer owns the actual write lock, while the committed peer
        # remains readable. The attempting process cannot publish before exit.
        with closing(sqlite3.connect(db,isolation_level=None)) as locker:
            locker.execute("BEGIN IMMEDIATE")
            (control/"prepared").touch()
            await_file(control/"busy",p)
            if mode=="cancel":(control/"cancel").touch()
            (control/"release").touch()
            out,err=p.communicate(timeout=12)
            if p.returncode:raise RuntimeError(err)
            locker.execute("ROLLBACK")
    finally:
        if p.poll() is None:p.kill();p.wait()
    state=run.catalog_state(where)
    outcome=json.loads(out)
    expected=version=="candidate" and mode=="same"
    if outcome["accepted"]!=expected or outcome["Commits"]!=0 or state["fits"]!=(1 if mode=="stale" else 2):
        raise RuntimeError(f"{version}/{mode} verified publication acknowledgement: {outcome}, {state}")
    run.run(a,exe,"co-verify-peer",where,variants=written_variant)
    return dict(outcome=outcome,committedRows=state["fits"],verifiedPeerVariant=written_variant)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",required=True,type=Path);p.add_argument("--caller",required=True,type=Path)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--rows",type=int,default=24)
    p.add_argument("--repeats",type=int,default=8);p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    if min(a.repeats,a.rows)<1:p.error("Use positive counts")
    report=dict(forced={},postPublishBusy={},natural=[])
    with tempfile.TemporaryDirectory(prefix="fit-public-writes-") as tmp:
        root=Path(tmp);binaries={v:stage(a,root,v) for v in ("batched","candidate")}
        for v,exe in binaries.items():
            report['forced'][v]={m:forced(a,root,exe,v,m) for m in ("same","distinct","stale","cancel","hold")}
            report["postPublishBusy"][v]={m:postpublish(a,root,exe,v,m) for m in ("same","different","cancel","stale")}
        for i in range(a.repeats):
            for v in (list(binaries) if i%2==0 else list(reversed(binaries))):
                for disjoint in (False,True):
                    report["natural"].append(dict(version=v,trial=i+1,disjoint=disjoint,
                        case=natural(a,root,binaries[v],f"r-{i}-{v}-{disjoint}",disjoint)))
                    a.output.write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":main()
