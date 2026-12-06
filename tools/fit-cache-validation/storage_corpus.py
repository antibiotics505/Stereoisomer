"""Run published CPU contacts with generated source geometry, and measure a common set of storage rows."""
import argparse
from collections import Counter
import copy
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import time

import corpus_ledger as ledger
import envelope
import rigid
import run
from receipt_wire import canonical_receipt

HERE = Path(__file__).resolve().parent
PRIOR_CORE = "a74a8de47c26db3edc95cc3553789c74340cca23"
PRIOR_CALLER = "4ece315c25fd0fd006dba9a02fa39e930ad2c497"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args],text=True)


def inventory(repo, refs):
    found={}
    for ref in dict.fromkeys(refs):
        histories=git(repo,"rev-list",ref).splitlines()
        # Union of reachable tree paths, including deleted files. A shallow clone is not sufficient.
        allpaths=set()
        for sha in histories:
            allpaths.update(git(repo,"ls-tree","-r","--name-only",sha).splitlines())
        tree=git(repo,"ls-tree","-r","--name-only",ref).splitlines()
        found[ref]={"sha":git(repo,"rev-parse",ref).strip(),"commitsTraversed":len(histories),
                    "tipFiles":len(tree),"historicalPathCount":len(allpaths),
                    "tipExtensions":dict(Counter(Path(s).suffix.lower() for s in tree)),
                    "historicExtensions":dict(Counter(Path(s).suffix.lower() for s in allpaths)),
                    "potentialNonSourceAssets":sorted(p for p in allpaths if Path(p).suffix.lower() not in
                        (".cs",".csproj",".md",".py",".json",".xml",".gitignore","")),
                    "xmlAndJson":sorted(p for p in allpaths if Path(p).suffix.lower() in (".xml",".json"))}
    return {"isShallow":git(repo,"rev-parse","--is-shallow-repository").strip()=="true","refs":found}


def pinned_args(args, stage, core_ref=PRIOR_CORE, caller_ref=PRIOR_CALLER):
    result=copy.copy(args)
    for target,ref,package in (("core",core_ref,"SharedCore"),("caller",caller_ref,"Source")):
        dst=stage/target;dst.mkdir()
        with tempfile.TemporaryFile() as f:
            subprocess.run(["git","-C",getattr(args,target),"archive",ref,package],stdout=f,check=True)
            f.seek(0)
            with tarfile.open(fileobj=f) as bundle:bundle.extractall(dst,filter="data")
        setattr(result,target,dst)
    result.source_hashes={}
    return result


def build_entry(args, dll, entry):
    src=dll.parents[3]
    if entry!="CorpusReplay":shutil.copy2(HERE/"CorpusExport.cs",src)
    shutil.copy2(HERE/(entry+".cs"),src)
    if entry=="CorpusRigid":
        checks=src/"RigidChecks.cs"
        checks.write_text(checks.read_text().replace("static Geometry Box(","internal static Geometry Box(")
                          .replace("static (Geometry Geometry,int[] Labels) Plates(","internal static (Geometry Geometry,int[] Labels) Plates("))
    cfg=src/"Runner.csproj"
    name="RatkinFacePlaybackTest."+entry if entry=="CorpusSheets" else entry
    code,n=re.subn(r"<StartupObject>[^<]+</StartupObject>",f"<StartupObject>{name}</StartupObject>",cfg.read_text())
    if n!=1:raise ValueError("Missing runner entry point")
    cfg.write_text(code)
    proc=subprocess.run([args.dotnet,"build",cfg,"--no-restore","-c","Release","-v","quiet"],text=True,capture_output=True)
    if proc.returncode:raise RuntimeError("\n".join(x for x in proc.stdout.splitlines() if "error " in x)+proc.stderr)


def monitored(cmd,root):
    peak={};samples=0
    proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    while True:
        for k,v in ledger.files(root).items():peak[k]=max(peak.get(k,0),v)
        samples+=1
        if proc.poll() is not None:break
        time.sleep(.002)
    out,err=proc.communicate()
    if proc.returncode:raise RuntimeError(f"{cmd} failed\n{out}\n{err}")
    return {"sampleCount":samples,"sampledMax":peak,"afterProcessExit":ledger.files(root),"stdout":out.strip()}


def replay_engines(args,prior,stage):
    def build(which,source,baseline=False):
        tmp=stage/which;tmp.mkdir()
        exe=run.build(source,tmp,baseline=baseline);build_entry(source,exe,"CorpusReplay")
        return exe
    engines={"prior":build("prior-provider",prior)}
    uat=build("uat-provider",args,True)
    if args.candidate:
        engines["candidate"]=build("current-provider",args)
    return uat,engines


def seed_replays(args,engines,old,root,rows):
    results={}
    for name,dll in engines.items():
        results[name]={}
        for phase in ("direct","migration"):
            if phase=="migration" and len(rows)>512:
                results[name][phase]={"skipped":"Original UAT writer accepts at most 512 entries per store"}
                continue
            dest=root/"replay"/name/phase;dest.mkdir(parents=True)
            exe=dll if phase=="direct" else old
            logs=[]
            for group in ("soft","rigid"):
                logs.append(monitored([args.dotnet,exe,dest,"seed",root,group],dest))
            before=ledger.files(dest)
            if phase=="migration":logs.append(monitored([args.dotnet,dll,dest,"migrate",root],dest))
            after=ledger.files(dest)
            # A fresh provider process and connection check the entire store across save/session boundaries.
            reopened=int(subprocess.check_output([args.dotnet,dll,dest,"read",root],text=True).strip())
            if reopened!=len(rows):raise ValueError("Incomplete reopened store")
            # Read-sidecar creation by Python cannot affect reported fit store bytes.
            results[name][phase]={"stages":logs,"beforeMigrationOrFinalDirect":before,"after":after,"reopenedRows":reopened,
                "sqlite":ledger.sqlite_ledger(dest/"install/ClothingFitCache59/fits.sqlite3",rows)}
    return results


def mixed_fallback(args,prior,tmp,root,reference,uat):
    # New provider paired with the previous actual core. Compare compressed bytes, stored
    # basis, per-row stamps/metadata and history, and verify the paired new reader afterwards.
    import sqlite3
    source=copy.copy(args);source.core=prior.core
    exe=run.build(source,tmp);build_entry(source,exe,"CorpusReplay")
    dest=root/"mixed-old-core";dest.mkdir()
    count=0
    for group in ("soft","rigid"):
        count+=int(subprocess.check_output([args.dotnet,exe,dest,"seed",root,group],text=True).strip())
    def packets(folder):
        path=folder/"install/ClothingFitCache59/fits.sqlite3"
        with sqlite3.connect(f"file:{path}?mode=ro",uri=True) as db:
            return db.execute("""select f.addr,k,fmt,p1.data,p2.data,receipt,stamp,p3.data from fits f
                join payloads p1 on f.p=p1.id left join payloads p2 on f.b=p2.id
                left join payloads p3 on f.h=p3.id order by f.addr""").fetchall()
    mixed,previous=packets(dest),packets(root/"replay/prior/direct")
    def logical(row):
        addr,key,fmt,data,basis,receipt,stamp,history=row
        return addr,key,fmt,data,basis,canonical_receipt(receipt),history
    if (len(mixed)!=count or len(previous)!=count or any(logical(a)!=logical(b) or
            (a[5]==b[5] and a[6]!=b[6]) for a,b in zip(mixed,previous))):
        raise ValueError("Mixed fallback changed a key, geometry packet, basis, receipt or history")
    # The ordinary reader authenticates each row against its own exact receipt bytes.
    subprocess.run([args.dotnet,reference,dest,"read",root],check=True)
    tests={"priorPacketRowsEqual":sum(a==b for a,b in zip(mixed,previous)),
           "decodedReceiptAndOriginalGeometryRowsEqual":count,"newReaderVerifiedAll":True}
    old_migration=packets(root/"replay/prior/migration")
    for mode, reader in (("targeted",reference),("backgroundWithPreviousCore",exe)):
        trial=root/mode;trial.mkdir()
        for group in ("soft","rigid"):
            subprocess.run([args.dotnet,uat,trial,"seed",root,group],check=True,stdout=subprocess.DEVNULL)
        # A direct Read(key, epoch, slot) imports only its own legacy file first.
        read_mode="read" if mode=="targeted" else "migrate"
        rows=int(subprocess.check_output([args.dotnet,reader,trial,read_mode,root],text=True).strip())
        if rows!=count or packets(trial)!=old_migration:
            raise ValueError(mode+" changed the previous raw import, receipt or history")
        tests[mode+"PriorPacketRowsEqual"]=rows
    return tests


def subset(root,dest):
    source=json.loads((root/"manifest.json").read_text())
    source["rows"]=[r for r in source["rows"] if r["completeOutfit"]]
    source["selection"]="Only complete wardrobes from the original attempt counts and rejection log"
    dest.mkdir()
    (dest/"blobs").symlink_to((root/"blobs").resolve(),target_is_directory=True)
    (dest/"manifest.json").write_text(json.dumps(source,indent=2)+"\n")
    return source["rows"]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",required=True,type=Path);p.add_argument("--caller",required=True,type=Path)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--output-dir",required=True,type=Path)
    p.add_argument("--factor",type=int,default=1,choices=range(1,5))
    p.add_argument("--sweep",type=int,default=192,help="Continuous support cases per solver, additional to main wardrobes")
    p.add_argument("--candidate",action="store_true",help="Also replay into current checkout, including V1 migration")
    p.add_argument("--complete-outfits",action="store_true",help="Also measure just the main wardrobes that delivered every layer")
    p.add_argument("--reuse-manifest",action="store_true",help="Skip solves and compare the unmodified exported manifest(s)")
    a=p.parse_args();a.core=a.core.resolve();a.caller=a.caller.resolve();a.source_hashes={}
    root=a.output_dir.resolve();root.mkdir(parents=True,exist_ok=True)
    if a.sweep<0:p.error("Sweep count must be nonnegative")
    inventory_data={name:inventory(getattr(a,name),[uat,prior,"HEAD"]) for name,uat,prior in (
        ("core",run.BASE_CORE,PRIOR_CORE),("caller",run.BASE_CALLER,PRIOR_CALLER))}
    if any(data["isShallow"] for data in inventory_data.values()):
        raise ValueError("Complete public UAT ancestry is required for the asset inventory")
    if (root/"replay").exists() or ((root/"install").exists() and not a.reuse_manifest):
        raise ValueError("Use an unused output directory, or copy only manifests and blobs for --reuse-manifest")
    with tempfile.TemporaryDirectory(prefix="fit-corpus-") as d:
        stage=Path(d);prior=pinned_args(a,stage)
        variants=[(root,0)]
        if a.sweep:variants.append((root/"sweep",a.sweep))
        if not a.reuse_manifest:
            hashes={}
            for name,entry,builder in (("soft","CorpusSheets",envelope.executable),("rigid","CorpusRigid",rigid.stage)):
                build=stage/name;build.mkdir()
                dll,source_hash,*_=builder(prior,build,"candidate");hashes[name]=source_hash
                build_entry(prior,dll,entry)
                for out,samples in variants:
                    out.mkdir(exist_ok=True)
                    subprocess.run([a.dotnet,dll,out,str(a.factor),str(samples)],check=True)
            for out,samples in variants:
                ledger.manifest(out,{"sweepSamplesPerSolver":samples,"factor":a.factor,"solverHashes":hashes,
                                     "sourceVersions":[PRIOR_CORE,PRIOR_CALLER],"sourceHashes":prior.source_hashes})
        report={"inventory":inventory_data,"trials":{},"sampleNote":"2 ms polling plus traversal; peak is an observed lower bound. st_blocks*512."}
        uat,engines=replay_engines(a,prior,stage)
        for i,(sample,_) in enumerate(variants):
            rows=json.loads((sample/"manifest.json").read_text())["rows"]
            report["trials"]["sweep" if i else "wardrobes"]={"fitCount":len(rows),
                "layouts":ledger.layout_comparison(sample,rows),
                "store":seed_replays(a,engines,uat,sample,rows)}
        if a.complete_outfits:
            dest=root/"complete";rows=subset(root,dest)
            report["trials"]["completeWardrobes"]={"fitCount":len(rows),
                "layouts":ledger.layout_comparison(dest,rows),"store":seed_replays(a,engines,uat,dest,rows)}
        if a.candidate:
            mix=stage/"mixed";mix.mkdir()
            report["mixedOlderCore"]=mixed_fallback(a,prior,mix,root,engines["candidate"],uat)
        (root/"ledger.json").write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":main()
