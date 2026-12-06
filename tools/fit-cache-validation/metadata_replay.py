"""Replay exported public solver fits through both actual providers and the UAT importer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import corpus_ledger
import storage_corpus

CORE = "1070cde389925970edeab80b52c786ef33500730"
CALLER = "54a4a6de225d9a012ff1f5b8de5957ad77ab1bed"


def reread(dotnet, exe, root, corpus, count, profile):
    out = subprocess.check_output([dotnet,exe,root,"read",corpus],text=True,
                                  env=dict(os.environ,FIT_REPLAY_SAVE_ROOT=str(profile)))
    if int(out.strip()) != count:
        raise ValueError("Provider changed the verified fit count")
    return count


def checkpoint_identity(path):
    # Cold open/close may recreate empty WAL sidecars. Check the closed durable DB itself.
    with path.open("rb") as f:
        return (path.stat().st_size, path.stat().st_mtime_ns, hashlib.file_digest(f,"sha256").hexdigest())


def compare(args, engines, uat, label, sample):
    manifest = sample / "manifest.json"
    data = manifest.read_bytes()
    rows = json.loads(data)["rows"]
    root = args.work / label
    root.mkdir()
    meta = {"fits":len(rows), "distinctBodyStreams":len({r["body"] for r in rows}),
            "manifestSha256":hashlib.sha256(data).hexdigest(), "arms":{}}
    for mode in ("direct","automatic-v1"):
        if mode=="automatic-v1" and len(rows)>512:
            continue
        for arm,exe in engines.items():
            dest = root / (arm+"-"+mode)
            dest.mkdir()
            seed = exe if mode=="direct" else uat
            events = [storage_corpus.monitored([args.dotnet,seed,dest,"seed",sample,group],dest)
                      for group in ("soft","rigid")]
            if mode=="automatic-v1":
                events.append(storage_corpus.monitored([args.dotnet,exe,dest,"migrate",sample],dest))
            disk = corpus_ledger.files(dest)
            db = dest / "install" / "ClothingFitCache59" / "fits.sqlite3"
            # Each read verifies every geometry bit, exact slot/signature and each ordered Recent.
            # The second process uses a new profile path in the same provider installation.
            other = dest / "other-profile"
            other.mkdir()
            before = checkpoint_identity(db)
            counts = {arm:reread(args.dotnet,exe,dest,sample,len(rows),other)}
            if arm=="prior":
                counts["candidate"] = reread(args.dotnet,engines["candidate"],dest,sample,len(rows),other)
            if before!=checkpoint_identity(db):
                raise ValueError("Cross-profile read modified the durable database")
            replayed = 0
            if mode=="direct" and len(rows)<=512:
                for group in ("soft","rigid"):
                    replayed += int(subprocess.check_output([args.dotnet,engines["candidate"],dest,
                        "seed",sample,group],text=True))
                if replayed!=len(rows) or before!=checkpoint_identity(db):
                    raise ValueError("Equivalent writes changed the original database")
            if any(other.rglob("*")):
                raise ValueError("Data escaped the installation")
            meta["arms"][dest.name] = dict(files=disk, stages=events,
                decodedAcrossProfile=counts, repeatedWriteRowsUnchanged=replayed, ledger=corpus_ledger.sqlite_ledger(db,rows))
    return meta


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("core","caller","work","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--sample",action="append",required=True,metavar="LABEL=DIRECTORY")
    p.add_argument("--dotnet",default="dotnet")
    a = p.parse_args()
    a.core,a.caller = a.core.resolve(),a.caller.resolve()
    a.source_hashes = {}
    a.candidate = True
    a.work.mkdir(parents=True,exist_ok=True)
    report = {"prior":[CORE,CALLER],"samples":{}}
    with tempfile.TemporaryDirectory() as tools:
        stage = Path(tools)
        prior = storage_corpus.pinned_args(a,stage,CORE,CALLER)
        uat,engines = storage_corpus.replay_engines(a,prior,stage)
        for arg in a.sample:
            label,sep,location = arg.partition("=")
            if not sep or Path(label).name!=label or label in ("",".","..") or label in report["samples"]:
                p.error("Use a unique label and a corpus directory")
            report["samples"][label] = compare(a,engines,uat,label,Path(location).resolve(strict=True))
            report["productionSourceHashes"] = {"prior":prior.source_hashes,"candidate":a.source_hashes}
            a.output.write_text(json.dumps(report,indent=2)+"\n")
            print(label,"verified",flush=True)


if __name__=="__main__":
    main()
