"""Stream and compare the decoded contents of clean, stopped fit stores, using temporary offline copies."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from run import HERE, build


def fingerprint(path):
    st=path.stat()
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns


def stopped_state(source):
    state=[fingerprint(source)]
    for suffix in ("-journal","-wal","-shm"):
        side=Path(str(source)+suffix)
        try:
            stamp=fingerprint(side)
        except FileNotFoundError:
            state.append(None)
            continue
        # A stopped WAL store can retain its empty WAL and a shared-memory index after
        # a reader closes. Only the DB is needed then. Never omit a nonempty journal.
        if suffix!="-shm" and stamp[2]!=0:
            raise ValueError("Use a clean checkpointed database")
        state.append(stamp)
    return state


def snapshot(source, directory):
    before=stopped_state(source)
    shutil.copyfile(source,directory/"fits.sqlite3")
    if before!=stopped_state(source):
        raise ValueError("Source changed while copying")


def executable(args, build_dir):
    dll=build(args,build_dir)
    src=dll.parents[3]
    shutil.copy2(HERE/"InstalledVerify.cs",src)
    project=src/"Runner.csproj"
    project.write_text(project.read_text().replace(">Program</StartupObject>",">InstalledVerify</StartupObject>"))
    r=subprocess.run([args.dotnet,"build",project,"--no-restore","-c","Release","-v","quiet"],text=True,capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stdout+r.stderr)
    return dll


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",type=Path,required=True)
    p.add_argument("--caller",type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--store",type=Path,action="append",required=True,help="Repeat for the same cohort from another install")
    p.add_argument("--work-dir",type=Path,help="Local directory with temporary space for the largest store")
    a=p.parse_args()
    arms=[]
    with tempfile.TemporaryDirectory(prefix="fit-verify-",dir=a.work_dir) as work:
        exe=executable(a,Path(work))
        for original in a.store:
            try:
                with tempfile.TemporaryDirectory(dir=work) as tmp:
                    dest=Path(tmp)
                    snapshot(original.resolve(strict=True),dest)
                    proc=subprocess.run([a.dotnet,exe,dest],capture_output=True,text=True)
                    arm=json.loads(proc.stdout) if proc.returncode==0 else {"verified":False}
            except (OSError,ValueError):
                arm={"verified":False}
            arms.append(arm)
    fields=("rows","keys","normalizedBodies","receipts","orderedRecent")
    valid=all(arm["verified"] for arm in arms)
    matches=valid and all(all(a[k]==arms[0][k] for k in fields) for a in arms)
    print(json.dumps({"arms":arms,"allVerified":valid,"sameDecodedRows":matches if len(arms)>1 else None},indent=2))
    raise SystemExit(0 if valid and matches else 1)


if __name__=="__main__":main()
