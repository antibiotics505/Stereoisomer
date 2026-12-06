"""Isolate SQLite handle reuse across full caller frames on the candidate's identical seeded store."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
from unittest.mock import patch

import cold_owner
import foreground_tail
import identity
import provider_ab
from reader_spares import variant_source

HASH=foreground_tail.hashfile


def compile_variants(a,seed):
    build=json.loads((a.formal/"build/binaries.json").read_text())["variants"]["candidate"]
    original=Path(build["provider"]["exe"]).parents[3]
    sources={"shared":original,"distinct":Path(seed["targets"]["distinct"]["exe"]).parents[3]}
    if a.migration:
        sources["migration"]=a.formal/"build/candidate/full-migration"
        if not sources["migration"].is_dir():raise ValueError("Build the full-provider migration control before this supplement")
        (a.work/"templates").mkdir()
        for name in ("v1","candidate-fullMigration"):
            shutil.copytree(a.formal/"templates"/name,a.work/"templates"/name)
    bins={};fingerprints={};jobs=[]
    for mode,source in sources.items():
        fingerprints[mode]={p.name:HASH(p) for p in sorted(source.glob("*.cs"))}
        bins[mode]={}
        for n in (1,2):
            root=a.work/(mode+str(n))
            shutil.copytree(source,root,ignore=shutil.ignore_patterns("bin","obj"))
            for name in ("FitSqlite","FitCacheDatabaseV2"):
                path=root/(name+".cs");path.write_text(variant_source(name,path.read_text(),n))
            (root/"SpareCounters.cs").write_text(
                'internal static class ReaderSpareChecks {internal static int Opens,Closes;'
                'internal static readonly System.Collections.Concurrent.ConcurrentQueue<object> Misses=new();'
                'internal static void Miss(string slot,string key,string path,long epoch,Exception? error=null)'
                '=>Misses.Enqueue(new {slot,key,path,epoch,exception=error?.GetType().FullName,message=error?.Message,'
                'origin=error?.TargetSite?.ToString(),stack=error?.StackTrace});}')
            if mode=="migration":
                sheet=root/"SheetFitWork59.cs"
                provider_ab.change(sheet,"   if(saved!=null){",
                    '   if(saved==null)ReaderSpareChecks.Miss(input.Receipt?.Slot.Id,input.Key,file==null?"no-body":"decode-rejected",epoch);\n   if(saved!=null){')
                provider_ab.change(sheet,"epoch=e.ObservedEpoch??-1;",
                    'epoch=e.ObservedEpoch??-1; ReaderSpareChecks.Miss(input.Receipt?.Slot.Id,input.Key,"busy",epoch,e);')
                provider_ab.change(sheet,"or FormatException){epoch=-1;}",
                    'or FormatException){epoch=-1; ReaderSpareChecks.Miss(input.Receipt?.Slot.Id,input.Key,"storage-error",epoch,e);}')
            provider_ab.change(root/"FramePerf.cs", "mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,",
                    "nativeOpens=ReaderSpareChecks.Opens,nativeCloses=ReaderSpareChecks.Closes,mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,")
            provider_ab.change(root/"OwnerLatency.cs",'frameColumns=new[]{',
                    'misses=ReaderSpareChecks.Misses.ToArray(),nativeOpens=ReaderSpareChecks.Opens,nativeCloses=ReaderSpareChecks.Closes,frameColumns=new[]{')
            jobs.append((mode,n,root))
    def compile_job(job):
        mode,n,root=job
        identity.compile_project(a.dotnet,root/"Runner.csproj")
        exe,=(root/"bin/Release").glob("net*/Runner.dll")
        return mode,n,{"exe":str(exe.resolve()),"sha256":HASH(exe)}
    with ThreadPoolExecutor(max_workers=2) as compiler:
        for mode,n,artifact in compiler.map(compile_job,jobs):
            bins[mode][str(n)]=artifact
    info=dict(bins=bins,completeSourceFingerprints=fingerprints)
    (a.work/"build.json").write_text(json.dumps(info,indent=2)+"\n")
    return info


def handoff(a,seed,mode,root,exe):
    with tempfile.TemporaryDirectory(dir=a.work) as tmp:
        profile=Path(tmp)/"new-save";profile.mkdir()
        pages=cold_owner.control_pages((root,profile),"warm")
        if pages["error"] or pages["pages"]-pages["residentAfter"]>1:raise ValueError(pages)
        old=seed["targets"][mode]
        row=cold_owner.invoke(a,exe,"sheet-contact",(root,profile),study=False,prime=False)
        provider_ab.verify_worker(row,a.rows,a.rows,old["digest"])
        if row["solved"] or row["committedThisPhase"] or row["Failures"] or any(profile.iterdir()):
            raise ValueError("Prepared foreground did not hit cleanly")
    return dict(ownerMs=row["raw"]["ownerFrameWorkMs"][:row["activeFrames"]],fileCache=pages,
        runtime=row["runtime"],nativeOpens=row["nativeOpens"],nativeCloses=row["nativeCloses"],
        firstReadyMs=row["firstReadyMs"],peakRssBytes=row["peakRssBytes"],writes=row["committedThisPhase"],
        hits=row["diskHits"],solves=row["solved"],digest=row["digest"],queue=row["finalQueue"])


def migration_trial(a,exe,rep,order):
    # Retain the measured stats and the independent verifier's reason for a miss
    # even when the ordinary strict stage checker rejects the trial.
    capture=[]
    invoke=cold_owner.invoke
    def observe(args,program,mode,paths,**opts):
        if mode=="sheet-contact":
            opts.update(study=True)  # outside the measured trial
        row=invoke(args,program,mode,paths,**opts)
        if mode in ("sheet-real-auto","sheet-contact"):
            capture.append(dict(mode=mode,install=str(paths[0]),profile=str(paths[1]),digest=row["digest"],
                ownerMs=row["raw"]["ownerFrameWorkMs"][:row["activeFrames"]],firstReadyMs=row["firstReadyMs"],
                hits=row["diskHits"],solves=row["solved"],writes=row["committedThisPhase"],queue=row["finalQueue"],
                failures=row["Failures"],stats=row["study"]["misses"]))
        return row
    variants={"variants":{"candidate":{"fullMigration":{"exe":str(exe)}}}}
    try:
        with patch.object(cold_owner,"invoke",observe):
            row=cold_owner.stage(a,variants,"candidate","automatic",False,"warm",rep+1,order)
    except (ValueError,RuntimeError) as error:
        row=None
        problem=str(error)
    else:
        problem=None
    original=a.work/"templates/candidate-fullMigration/install/ClothingFitCache59/fits.sqlite3"
    with sqlite3.connect(original.as_uri()+"?mode=ro&immutable=1",uri=True) as conn:
        for c in capture:
            for miss in c["stats"]:
                addr=b"\x01"+bytes.fromhex(miss["slot"])
                stored=conn.execute("select k,fmt from fits where addr=?",(addr,)).fetchone()
                miss["sameExactKeyInInitialStore"]=stored==(bytes.fromhex(miss["key"]),15)
    return row,capture,problem


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("work","formal","million","output"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--build-only",action="store_true");p.add_argument("--migration",action="store_true");p.add_argument("--reuse-build",action="store_true")
    p.add_argument("--migration-witness",action="store_true",
        help="Collect exact-key, exception and independent reopen evidence in the one-spare production path only")
    a=p.parse_args()
    a.work=a.work.resolve();a.formal=a.formal.resolve();a.million=a.million.resolve()
    a.work.mkdir(parents=True,exist_ok=True)
    seed=json.loads((a.million/"candidate/seed.json").read_text())
    root=a.million/"candidate/install";db=foreground_tail.dbpath(root);fingerprint=(HASH(db),db.stat().st_mtime_ns)
    if fingerprint!=(seed["fileSha256"],seed["mtime"]):raise ValueError("Seed mismatch")
    a.rows,a.vertices,a.period_ms,a.burst,a.archive_rows,a.archive_vertices=96,256,8,4,256,1024
    a.full_migration,a.historical,a.identical_baseline=True,False,False
    a.record_hit_shortfall=True;a.candidate_prefix=False
    if a.migration_witness:a.migration=True
    info=json.loads((a.work/"build.json").read_text()) if a.reuse_build else compile_variants(a,seed)
    if a.build_only:return
    runs=[];failed=[];out=dict(seed=seed,build=info,runs=runs,failedTrials=failed,scope="Fresh process; identical candidate install and callback path. Both arms instrument successful native opens/closes.")
    for rep in range(a.repeats):
        for order,spares in [("AB",(1,2)),("BA",(2,1))]:
            modes=["migration"] if a.migration_witness else list(info["bins"])
            for mode in modes[rep%len(modes):]+modes[:rep%len(modes)]:
                for n in spares:
                    if a.migration_witness and n!=1:continue
                    artifact=info["bins"][mode][str(n)];exe=Path(artifact["exe"])
                    if HASH(exe)!=artifact["sha256"]:raise ValueError("Changed binary")
                    if mode=="migration":
                        row,capture,error=migration_trial(a,exe,rep,order)
                        if error is not None:
                            failed.append(dict(mode=mode,order=order,trial=rep+1,spares=n,error=error,processes=capture))
                            a.output.write_text(json.dumps(out,separators=(",",":"))+"\n")
                            continue
                        row["measuredAndIndependentProbe"]=capture
                        row["nativeOpens"]=row["study"]["nativeOpens"]
                        row["nativeCloses"]=row["study"]["nativeCloses"]
                        if any(c["hits"]!=a.rows or c["solves"] or c["writes"] for c in capture if c["mode"]=="sheet-contact"):
                            failed.append(dict(mode=mode,order=order,trial=rep+1,spares=n,
                                error="Reopen hit shortfall",processes=[c for c in capture if c["mode"]=="sheet-contact"]))
                        if not row["exactHitMix"]:
                            failed.append(dict(mode=mode,order=order,trial=rep+1,spares=n,
                                error="Unexpected recomputation",hits=row["diskHits"],archiveVerified=row["verifiedArchive"]))
                    else:row=handoff(a,seed,mode,root,exe)
                    row.update(spares=n,mode=mode,order=order,trial=rep+1)
                    runs.append(row)
                    print(rep+1,order,mode,n,cold_owner.quant(row["ownerMs"])["p95"],flush=True)
                    a.output.write_text(json.dumps(out,separators=(",",":"))+"\n")
    if fingerprint!=(HASH(db),db.stat().st_mtime_ns):raise ValueError("Prepared database changed")
    summary={}
    for mode in info["bins"]:
        for n in (1,2):
            group=[r for r in runs if r["spares"]==n and r["mode"]==mode]
            if not group:continue
            summary[f"{mode}/{n}"]=dict(completeTimedRuns=len(group),owner=cold_owner.quant([x for r in group for x in r["ownerMs"]]),
                firstReady=cold_owner.quant([r["firstReadyMs"] for r in group]),
                opens=[r["nativeOpens"] for r in group],
                perRunP95=[cold_owner.quant(r["ownerMs"])["p95"] for r in group],
                rss=cold_owner.quant([r["peakRssBytes"] for r in group]))
    digests={r["receiptAudit"]["digest"] for r in runs if r["mode"]=="migration"}
    if len(digests)>1:failed.append(dict(mode="migration",error="Migrated receipt digests differ",digests=sorted(digests)))
    out.update(completed=True,allChecksPassed=not failed,originalDbUnchanged=True,summary=summary)
    a.output.write_text(json.dumps(out,separators=(",",":"))+"\n")


if __name__=="__main__":main()
