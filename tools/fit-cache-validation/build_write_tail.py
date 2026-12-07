"""Build a portable small writer-tail pilot using the real queue, actual FitStore and FULL SQLite COMMIT."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re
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



def sealed_cases(manifest, expected_sha256):
    """Read only pinned case bytes, so recompiling the solver cannot change the test cohort."""
    data=manifest.read_bytes()
    seal=hashlib.sha256(data).hexdigest()
    if seal!=expected_sha256.lower():
        raise ValueError("Sealed kit manifest SHA-256 differs")
    proof=json.loads(data)
    base=manifest.resolve(strict=True).parent
    def read(name):
        path=(base/"cases"/name).resolve(strict=True)
        if not path.is_relative_to(base):
            raise ValueError("Case file lies outside the sealed kit")
        content=path.read_bytes()
        if hashlib.sha256(content).hexdigest()!=proof["files"].get("cases/"+name):
            raise ValueError("Case digest differs: "+name)
        return content
    files={"cases.json":read("cases.json")}
    rows=json.loads(files["cases.json"])
    if (len(rows)!=64 or sum(r["Format"]==5 for r in rows)!=32 or sum(r["Format"]==15 for r in rows)!=32
        or any(len({r[k] for r in rows})!=64 for k in ("Slot","Key"))
        or any(not re.fullmatch("[0-9A-F]{64}",r[k]) for r in rows for k in ("Slot","Key"))):
        raise ValueError("Expected 64 independent sealed cases")
    for row in rows:
        for name in (row["Body"],row["Source"]):
            matched=re.fullmatch(r"blobs/([0-9A-F]{64})\.bin",name)
            if not matched or matched[1].lower()!=proof["files"].get("cases/"+name):
                raise ValueError("Case blob name differs from its content digest")
            if name not in files:
                files[name]=read(name)
    return files,proof["sourceManifest"],dict(kitManifestSha256=seal,casesSha256=proof["files"]["cases/cases.json"])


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
    for name in ("kit","core","caller"):
        p.add_argument("--"+name,type=Path,required=True)
    inputs=p.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--manifest",type=Path,help="Full public solver sweep")
    inputs.add_argument("--sealed-cases",type=Path,help="Verified R12 write-kit.json or R13 storage-kit.json")
    p.add_argument("--seal-sha256",help="Expected manifest SHA-256 from the independently verified source kit")
    p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--seed",action="append",type=Path,default=[],help="Stopped disjoint default and candidate stores, in this order")
    a=p.parse_args()
    if bool(a.sealed_cases)!=bool(a.seal_sha256):
        p.error("--sealed-cases requires --seal-sha256; use neither with --manifest")
    case_seal=None
    if a.sealed_cases:
        copied,source_manifest,case_seal=sealed_cases(a.sealed_cases,a.seal_sha256)
    else:
        source_manifest=digest(a.manifest)
    a.kit.mkdir(parents=True,exist_ok=False)
    if a.sealed_cases:
        (a.kit/"cases/blobs").mkdir(parents=True)
        for name,content in copied.items():
            (a.kit/"cases"/name).write_bytes(content)
    else:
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
    proof=dict(seedLayouts=layouts,officialSources=a.source_hashes,diagnosticSources=hooked,sourceManifest=source_manifest,
               sourceRefs={name:subprocess.check_output(["git","-C",path,"rev-parse","HEAD"],text=True).strip()
                           for name,path in (("core",a.core),("caller",a.caller))},
               files={f.relative_to(a.kit).as_posix():digest(f) for f in sorted(a.kit.rglob("*")) if f.is_file()})
    if case_seal:proof["caseSeal"]=case_seal
    (a.kit/"write-kit.json").write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    main()
