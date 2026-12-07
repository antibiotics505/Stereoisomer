"""Build a portable small writer-tail pilot using the real queue, actual FitStore and FULL SQLite COMMIT."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
import subprocess
import sqlite3
from contextlib import closing
from audit_growth import audit
import tempfile
from run import build

HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select(directory, manifest):
    corpus = json.loads(manifest.read_text())["rows"]
    if len(corpus)!=4015 or len({r["key"] for r in corpus}) != len(corpus):
        raise ValueError("Expected the 4,015 independent public-solver outputs")
    rng = random.Random(17229)
    sample = []
    for fmt in (5, 15):
        sample += rng.sample(sorted((r for r in corpus if r["format"] == fmt), key=lambda r:r["slotId"]),32)
    rng.shuffle(sample)
    directory.mkdir(parents=True)
    (directory/"blobs").mkdir()
    export=[]
    for r in sample:
        for role in ("body","source"):
            rel = Path(r[role])
            if rel.parent != Path("blobs") or rel.suffix!=".bin" or rel.stem != digest(manifest.parent/rel).upper():
                raise ValueError("Unexpected solver output/blob hash")
            if not (directory/rel).exists():
                shutil.copyfile(manifest.parent/rel,directory/rel)
        export.append(dict(Slot=r["slotId"],Key=r["key"],Format=r["format"],Shape=r["shape"],Outfit=r["outfit"],
                           Context=r["context"],Target=r["target"],Index=r["index"],Signature=r["signature"],
                           Body=r["body"],Source=r["source"],History=r["history"]))
    (directory/"cases.json").write_text(json.dumps(export,indent=2)+"\n")


def replace(path, before, after):
    code=path.read_text()
    if code.count(before)!=1:
        raise ValueError("Cannot uniquely place writer observation in "+path.name)
    path.write_text(code.replace(before,after))


def add_seeds(kit, paths):
    entries = []
    prior = None
    writes = {bytes.fromhex(r["Key"]) for r in json.loads((kit/"cases/cases.json").read_text())}
    for path in paths:
        path = path.resolve()
        if any(Path(str(path)+suffix).exists() for suffix in ("-wal","-shm","-journal")):
            raise ValueError("Expected a stopped seed without sidecars")
        evidence = audit(path)
        identity = (evidence["rowsSha256"],evidence["catalogueSha256"])
        if prior is not None and prior != identity:
            raise ValueError("Physical seed layouts must have identical rows and objects")
        prior = identity
        with closing(sqlite3.connect(path.as_uri()+"?immutable=1",uri=True)) as db:
            page = db.execute("pragma page_size").fetchone()[0]
            schema = db.execute("pragma user_version").fetchone()[0]
            keys = {row[0] for row in db.execute("SELECT k FROM fits")}
        if schema != 4 or len(keys) != evidence["rows"] or writes & keys or not keys:
            raise ValueError("Need disjoint, unique, full-key, schema 4 seeds")
        target = kit/"seeds"/(str(page)+".sqlite3")
        target.parent.mkdir(exist_ok=True)
        if target.exists(): raise ValueError("Duplicate page size")
        shutil.copyfile(path,target)
        entries.append(dict(page=page,schema=schema,rows=len(keys),file=target.relative_to(kit).as_posix(),
                            catalogue=identity[1],rowStamps=identity[0]))
    if entries and (len(entries)!=2 or entries[0]["page"]!=4096):
        raise ValueError("Supply the 4096-byte baseline then one alternative")
    return entries


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("kit","core","caller","manifest"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--seed",action="append",type=Path,default=[],help="Stopped disjoint default and candidate stores, in this order")
    a=p.parse_args()
    a.kit.mkdir(parents=True,exist_ok=False)
    select(a.kit/"cases",a.manifest)
    a.light_auto=True
    a.source_hashes={}
    with tempfile.TemporaryDirectory() as temp:
        exe=build(a,Path(temp),frames=True)
        src=exe.parents[3]
        shutil.copyfile(HERE/"WriteTailNative.cs",src/"WriteTailNative.cs")
        cfg=src/"Runner.csproj"
        replace(cfg,">FramePerf</StartupObject>",">WriteTailNative</StartupObject>")
        queue=src/"FitStore.Writer.cs"
        call="outcome=job.Persist(scope.Token)?FitWriteOutcome.Saved:FitWriteOutcome.Unavailable;"
        replace(queue,call,"global::WriteTailNative.Worker(job.Id.Address);\n                            try { "+call+" } finally { global::WriteTailNative.Persisted(); }")
        ack="job.Completion.TrySetResult(outcome);"
        replace(queue,ack,"global::WriteTailNative.Completing(job.Id.Address,outcome);\n                "+ack)
        barrier='using (EnterLoadTransition()) token.ThrowIfCancellationRequested();\n        db.Run("COMMIT");'
        replace(src/"FitCacheDatabaseV2.cs",barrier,barrier.replace('db.Run("COMMIT");','global::WriteTailNative.BeforeCommit();\n        db.Run("COMMIT");\n        global::WriteTailNative.AfterCommit();'))
        subprocess.run([a.dotnet,"build",cfg,"-c","Release","--no-restore","-v","quiet","-p:UseSharedCompilation=false"],check=True)
        for name in ("Runner.dll","Runner.deps.json","Runner.runtimeconfig.json"):
            shutil.copyfile(exe.parent/name,a.kit/name)
        hooked={name:digest(src/name) for name in ("FitStore.Writer.cs","FitCacheDatabaseV2.cs","WriteTailNative.cs")}
    for name in ("write_tail.py","native_pilot.py"):
        shutil.copyfile(HERE/name,a.kit/name)
    layouts=add_seeds(a.kit,a.seed)
    proof=dict(seedLayouts=layouts,officialSources=a.source_hashes,diagnosticSources=hooked,sourceManifest=digest(a.manifest),
               sourceRefs={name:subprocess.check_output(["git","-C",path,"rev-parse","HEAD"],text=True).strip()
                           for name,path in (("core",a.core),("caller",a.caller))},
               files={f.relative_to(a.kit).as_posix():digest(f) for f in sorted(a.kit.rglob("*")) if f.is_file()})
    (a.kit/"write-kit.json").write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    main()
