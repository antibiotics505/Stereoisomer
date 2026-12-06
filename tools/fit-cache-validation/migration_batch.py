"""Exercise batch rollback, priority cancellation, rapid resume and a concurrent clear with actual UAT files."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from run import HERE, LAST_PRESENTATION_CORE, build, invoke, roots


def stage(a, root, previous_binary):
    root.mkdir()
    args=copy.copy(a);args.source_hashes={}
    if previous_binary:
        # Compile without the additive ImportBatch member at all. This dispatches
        # through WriteWithHistory on the older, already-public V2 surface.
        args.core=root/"old-core"
        files=subprocess.check_output(["git","-C",a.core,"ls-tree","-r","--name-only",
            LAST_PRESENTATION_CORE,"SharedCore/Source"],text=True).splitlines()
        for name in files:
            p=args.core/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(subprocess.check_output(["git","-C",a.core,"show",LAST_PRESENTATION_CORE+":"+name]))
    exe=build(args,root)
    src=exe.parents[3]
    legacy=src/"FitStore.Legacy.cs";body=legacy.read_text()
    for signature,point in [("void PrepareLegacyRow(","prepare"),("void RetireLegacyFile(","retire")]:
        if body.count(signature)!=1:raise RuntimeError("Fixture barrier moved: "+signature)
        start=body.index("{",body.index(signature))+1
        body=body[:start]+f'\nglobal::MigrationBatchChecks.At("{point}");\n'+body[start:]
    legacy.write_text(body)
    store=src/"FitStore.cs"; body=store.read_text();marker="if(data==null&&mayMigrate){"
    if body.count(marker)!=1:raise RuntimeError("V2 miss barrier moved")
    store.write_text(body.replace(marker,marker+'\nMigrationBatchChecks.At("miss");'))

    shutil.copy2(HERE/"MigrationBatchChecks.cs",src)
    project=src/"Runner.csproj"
    config=project.read_text().replace("<StartupObject>Program<","<StartupObject>MigrationBatchChecks<")
    if not previous_binary:config=config.replace("</DefineConstants>",";GROUP_API</DefineConstants>")
    if "public int ImportGeometryBatch(" in (src/"FitCacheDatabaseV2.cs").read_text():
        config=config.replace("</DefineConstants>",";GEOMETRY_GROUP</DefineConstants>")
    project.write_text(config)
    rebuild(a,src)
    return exe,args.source_hashes["candidate"]


def rebuild(a,src):
    build_result=subprocess.run([a.dotnet,"build",src/"Runner.csproj","-c","Release","--no-restore","-v","quiet"],
                                text=True,capture_output=True)
    if build_result.returncode:raise RuntimeError(build_result.stdout+build_result.stderr)


def trial(a,exe,mode,where):
    return subprocess.run([a.dotnet,exe,mode,*where,"32"],text=True,capture_output=True,timeout=35)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core",type=Path,required=True)
    parser.add_argument("--caller",type=Path,required=True)
    parser.add_argument("--dotnet",default="dotnet")
    parser.add_argument("--output",type=Path)
    a=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="verified-legacy-group-") as wd:
        top=Path(wd); old=build(a,top,True)
        seed=roots(top,"uat-seed")
        subprocess.run(invoke(a,old,"seed",seed,32,64,16),check=True,capture_output=True)
        def inputs(label):
            where=roots(top,label);shutil.copytree(seed[1],where[1],dirs_exist_ok=True);return where
        results={"sourceFileSha256":{},"legacyRows":32,"vertices":64,"previousCore":{}}
        for prior in (False,True):
            name="previousCore" if prior else "candidate"
            exe,hashes=stage(a,top/name,prior)
            results["sourceFileSha256"][name]=hashes
            modes=["pause", "after-commit", "rapid-resume", "clear", "missing-key", "publish-before-probe"]
            if not prior:
                modes.append("transaction")
                if "public int ImportGeometryBatch(" in (a.core/"SharedCore/Source/FitCacheDatabaseV2.cs").read_text():
                    modes.append("raw-transaction")
            results[name]={}
            for mode in modes:
                where=inputs(name+"-"+mode)
                r=trial(a,exe,mode,where)
                if r.returncode:raise RuntimeError(f"{name}/{mode}: {r.stderr}\n{r.stdout}")
                row=results[name][mode]=json.loads(r.stdout)
                if mode in ("pause", "after-commit", "rapid-resume", "publish-before-probe"):
                    reopened=trial(a,exe,"verify",where)
                    if reopened.returncode:raise RuntimeError(reopened.stderr)
                    row["independentBitExactHits"]=json.loads(reopened.stdout)["firstHits"]
            if not prior:current=exe
        # Controlled faults in disposable source copies only. Each must reach its
        # intended safety assertion, rather than scoring a build error as a failure.
        results["negativeControls"]={}
        src=current.parents[3]
        controls=[
            ("unrelated-lock","FitStore.Legacy.cs","if(!HasLegacyFile(stem))return;","","missing-key","absent targeted row touched locked legacy store"),
            ("skip-second-read","FitStore.cs","data=database.Read(slot,key,format,epoch,out basis);","","publish-before-probe","lost exact-key fit committed"),
            ("drop-cancel","FitStore.Legacy.cs","activeMigration?.Cancel();","","pause","pause lost source"),
            ("replace-incumbent","FitCacheDatabaseV2.cs","if (Put(db,row,epoch,true))","if (Put(db,row,epoch,false))","transaction","old import replaced newer address"),
            ("ignore-admission-cancel","FitCacheDatabaseV2.cs","using (EnterLoadTransition()) token.ThrowIfCancellationRequested();","","transaction","cancelled group committed")
        ]
        if "raw-transaction" in results["candidate"]:
            controls.extend([
                ("overwrite-raw-incumbent","FitCacheDatabaseV2.cs","if (PutGeometry(db,row,epoch,true,out _))",
                 "if (PutGeometry(db,row,epoch,false,out _))","raw-transaction","old import replaced newer address"),
                ("ignore-raw-cancel","FitCacheDatabaseV2.cs","using (EnterLoadTransition()) token.ThrowIfCancellationRequested();",
                 "","raw-transaction","cancelled group committed")])
        for name,file,match,replace,mode,oracle in controls:
            p=src/file; original=p.read_text()
            if original.count(match)!=1:raise ValueError("Mutation anchor moved: "+name)
            try:
                p.write_text(original.replace(match,replace));rebuild(a,src)
                r=trial(a,current,mode,inputs(name))
                if not r.returncode or oracle not in r.stderr:raise RuntimeError("Missing negative oracle: "+name+" "+r.stderr)
                results["negativeControls"][name]=oracle
            finally:p.write_text(original)
    report=json.dumps(results,indent=2)
    if a.output:a.output.write_text(report+"\n")
    print(report)


if __name__=="__main__":main()
