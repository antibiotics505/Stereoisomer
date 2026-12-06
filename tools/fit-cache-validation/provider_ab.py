"""Compare the batched UAT optimization and a new paired checkout using the same engine marker and worker inputs."""
import argparse
import copy
import hashlib
import json
import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path

import envelope
import frames
import identity
import migration_frames
import rigid
import run
import slow_frames

HERE = Path(__file__).resolve().parent


def change(path, old, new):
    path.write_text(envelope.substitute(path.read_text(), old, new))


def engine_marker(dotnet, root, sdk_major):
    folder=root/"marker"
    folder.mkdir()
    project=folder/"IsoRim.csproj"
    project.write_text(f"""<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
      <TargetFramework>net{sdk_major}.0</TargetFramework><Deterministic>true</Deterministic>
      <DebugType>none</DebugType><PathMap>$(MSBuildProjectDirectory)=/fit-engine</PathMap>
    </PropertyGroup></Project>""")
    (folder/"NuGet.Config").write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    (folder/"Api.cs").write_text("namespace IsoRim; public sealed class Api { }")
    identity.compile_project(dotnet,project)
    return (folder/f"bin/Release/net{sdk_major}.0/IsoRim.dll").read_bytes()


def artifact(args, root, version, engine, *, sheets_only=False):
    folder = root / version
    folder.mkdir()
    a = copy.copy(args)
    a.source_hashes = {}
    a.light_auto = True  # No probes in the production storage/codec/worker functions.
    if version == "batched":
        a.core, a.caller = folder / "core", folder / "caller"
        for repo, sha, sub, dst in zip((args.core, args.caller), migration_frames.PINS[version],
                                       ("SharedCore/Source", "Source"), (a.core, a.caller)):
            migration_frames.pinned(repo, sha, sub, dst)
    exe, envelope_hash, _ = envelope.executable(a, folder, "candidate")
    src = exe.parents[3]
    ctor_hash = slow_frames.production_part(src, a.caller, None)
    receipt_hash = slow_frames.production_receipt(src, a.caller, None)
    (src / "IsoRim.dll").write_bytes(engine)
    change(src/"GameFixture.cs","namespace IsoRim { public sealed class Api { } }","")
    change(src/"Runner.csproj","</Project>",'<ItemGroup><Reference Include="IsoRim"><HintPath>IsoRim.dll</HintPath></Reference></ItemGroup></Project>')
    perf = src / "FramePerf.cs"
    change(perf,'var pending=new Queue<int>();var inFlight=new HashSet<int>();',
           'var selections=Enumerable.Range(0,n).Select(i=>new FixtureSelection($"cloth{Def(i)}",body)).ToArray();\n'
           '        var pending=new Queue<int>();var inFlight=new HashSet<int>();')
    change(perf,'receipt:()=>receipt);','receipt:()=>selections[id].For(receipt.Slot.Outfit));')
    # Counter reads follow the previous frame and precede the next start. The measurement
    # includes the first update and receipt selection, excluding sleep/yield and sampling.
    shutil.copy2(HERE / "SlowFrameCounters.cs",src)
    for loop in ("while(count<n){", "while(done<n){"):
        change(perf,loop+"\n            double t=Now();",loop+"\n            BeginRuntimeCounters(); double t=Now();")
    body=perf.read_text()
    if body.count("while(quiet<2){\n            double t=Now();")!=2:
        raise RuntimeError("Tail loops moved")
    perf.write_text(body.replace("while(quiet<2){\n            double t=Now();",
                                 "while(quiet<2){\n            BeginRuntimeCounters(); double t=Now();"))
    change(perf,"var now=Now();\n#if MAINTENANCE","var now=Now();EndRuntimeCounters(frameStart,now);\n#if MAINTENANCE")
    change(perf,"baseAlloc=GC.GetTotalAllocatedBytes(true);","_=RuntimeCounters.Read();baseAlloc=GC.GetTotalAllocatedBytes(true);")
    change(perf,"static void ResetMeasures(){","static void ResetMeasures(){runtimeFrames.Clear();")
    change(perf,"SheetRun(ram?n:8,verts,period,burst,false,ram?0:n+2000);",
           "SheetRun(ram?n:8,verts,period,burst,false,ram?0:n+2000,contact:true);")
    change(perf,'mode=="sheet-contact",mode=="sheet-sync"','mode is "sheet-contact" or "sheet-ram",mode=="sheet-sync"')
    change(perf,"mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,",
           "runtime=RuntimeReport(),mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,")
    change(perf,"int failures=0,hits=0;long entered=store.Commits;",
           "double workerCpu=0;int failures=0,hits=0;long entered=store.Commits;")
    change(perf,'for(int pass=0;pass<(op=="read"?4:1);pass++)',
           'double cpuStart=ThreadCpuMs();for(int pass=0;pass<(op=="read"?4:1);pass++)')
    change(perf,"if(!ok)failures++;\n            }","if(!ok)failures++;\n            }workerCpu=cpuStart<0?-1:ThreadCpuMs()-cpuStart;")
    change(perf,"elapsedMs=entire.Elapsed.TotalMilliseconds,closeoutMs=closeout,",
           "elapsedMs=entire.Elapsed.TotalMilliseconds,workerCpuMs=workerCpu,closeoutMs=closeout,")
    identity.compile_project(a.dotnet,src/"Runner.csproj","--no-restore")
    if sheets_only:
        return exe, None, dict(sources=a.source_hashes,publicEnvelope=envelope_hash,managedCtor=ctor_hash,receiptLogic=receipt_hash)
    # The joint-clearance fixture runs the real rigid kernel, its FitWork and prepared
    # envelope separately from the larger queue stress workload above.
    rigid_folder=folder/"joint"
    rigid_folder.mkdir()
    rigid_exe,fingerprint=rigid.stage(a,rigid_folder,"candidate")
    rs=rigid_exe.parents[3]
    check=rs/"RigidChecks.cs"
    counters=(HERE/"SlowFrameCounters.cs").read_text()
    cpu=counters[counters.index("    [StructLayout"):counters.index("    readonly record struct RuntimeCounters")]
    change(check,"using System.Diagnostics;","using System.Diagnostics;\nusing System.Runtime.InteropServices;")
    change(check,"internal static class RigidChecks {","internal static class RigidChecks {\n"+cpu)
    change(check,"var tickMs=new List<double>();","_=ThreadCpuMs();var tickCpu=new List<double>();var tickMs=new List<double>();")
    change(check,"long t=Stopwatch.GetTimestamp();","double cpuStart=ThreadCpuMs();long t=Stopwatch.GetTimestamp();")
    change(check,"tickMs.Add(Ms(t,Stopwatch.GetTimestamp()));","tickMs.Add(Ms(t,Stopwatch.GetTimestamp()));tickCpu.Add(cpuStart<0?-1:ThreadCpuMs()-cpuStart);")
    change(check,"ownerMs=Distribution(tickMs),","ownerMs=Distribution(tickMs),ownerFramesMs=tickMs,ownerCpuMs=tickCpu,\n"
           "            firstReadyMs=Ms(begin,visible.Values.Min(x=>x.End)),peakRssBytes=Process.GetCurrentProcess().PeakWorkingSet64,")
    identity.compile_project(a.dotnet,rs/"Runner.csproj","--no-restore")
    return (exe,rigid_exe),dict(sources=a.source_hashes["candidate"],publicEnvelope=envelope_hash,managedCtor=ctor_hash,
                    receiptLogic=receipt_hash,rigidLogic=fingerprint,rigidRunner=hashlib.sha256(rigid_exe.read_bytes()).hexdigest(),
                    runner=hashlib.sha256(exe.read_bytes()).hexdigest())


def fingerprints(where):
    result={}
    for path in where[0].rglob("*"):
        if path.is_file():
            stat=path.stat()
            with path.open("rb") as stream:
                digest=hashlib.file_digest(stream,"sha256").hexdigest()
            result[path.relative_to(where[0]).as_posix()]=(stat.st_size,stat.st_mtime_ns,digest)
    return result


def catalog(where):
    verified=run.catalog_state(where)
    path,=where[0].rglob("*.sqlite3")
    verified["packets"]={}
    with run.connection(path) as db:
        for role,column in (("result","p"),("basis","b")):
            sql=f"""SELECT hex(substr(data,1,1)),sum(uses),count(*),sum(length(data))
                    FROM payloads JOIN (SELECT {column} AS object,count(*) AS uses FROM fits
                    WHERE {column} IS NOT NULL GROUP BY {column}) ON payloads.id=object
                    GROUP BY hex(substr(data,1,1))"""
            verified["packets"][role]=[dict(tag=tag,rows=uses,objects=objects,uniqueDataBytes=size)
                for tag,uses,objects,size in db.execute(sql)]
    return verified


def timed(a,exe,mode,where):
    result=frames.process(a,exe,mode,where)
    if "runtime" in result:
        result["runtime"].pop("spans",None)  # The frame counters, ready IDs and fixed boundaries remain.
    return result


def ensure(ok, message, details):
    if not ok:
        raise RuntimeError(message+"\n"+json.dumps(details,default=str)[:4000])


def verify_worker(row,rows,hit,digest=None):
    ensure(row["count"]==rows and row["diskHits"]==hit and row["finalQueue"]["PendingCount"]==0 and
           row["finalQueue"]["Failed"]==0 and row["untrackedSheetWrites"]==0,"Worker completion",row)
    if digest is not None:ensure(row["digest"]==digest,"Geometry digest changed",row)


def collect(a,exe,tmp,label):
    raw=run.roots(tmp,label+"-raw")
    result={}
    result["firstWrite"]=timed(a,exe,"micro-write",raw)
    ensure(result["firstWrite"]["commits"]==a.rows,"Missing first write",result["firstWrite"])
    before=fingerprints(raw)
    repeated=timed(a,exe,"micro-repeat",raw)
    after=fingerprints(raw)
    ensure(repeated["commits"]==0 and before==after,"Repeat changed the store",repeated)
    result["sameWrite"]=dict(repeated,fileHashesEqual=True,logicalAllocated=run.disk(raw),catalog=catalog(raw))
    # Verification occurs in a separate process after closing the unchanged store. Reads
    # are measured on a first pass and three warm passes over the same geometry.
    hint=run.evict_hint(raw)
    reads=timed(a,exe,"micro-read",raw)
    ensure(reads["hits"]==a.rows*4 and reads["failures"]==0,"Verified duplicate did not reopen",reads)
    result["verifiedRead"]=dict(reads,fileEvictionHint=hint)
    for kind,cold,warm in (("soft","sheet-contact","sheet-contact"),("panel","panel-warm","panel-live")):
        where=run.roots(tmp,label+"-"+kind)
        first=timed(a,exe,cold,where)
        verify_worker(first,a.rows,0)
        if kind=="soft":ensure(first["changedVertices"]>0,"Fixture did not deform",first)
        result[kind+"Cold"]=dict(first,closedStore=run.disk(where),catalog=catalog(where))
        second_profile=where[0].parent/"second-profile";second_profile.mkdir()
        hint=run.evict_hint(where)
        again=timed(a,exe,warm,(where[0],second_profile))
        verify_worker(again,a.rows,a.rows,first["digest"])
        ensure(not list(second_profile.iterdir()),"Cache data escaped to the new profile",where)
        result[kind+"Reopen"]=dict(again,fileEvictionHint=hint)
    ram=timed(a,exe,"sheet-ram",run.roots(tmp,label+"-ram"))
    verify_worker(ram,a.rows,0,result["softCold"]["digest"])
    ensure(ram["ramHits"]==a.rows and ram["committedThisPhase"]==0,"RAM pass missed",ram)
    result["softRam"]=ram
    return result


def collect_rigid(a,exe,tmp,label,expected):
    where=run.roots(tmp,label+"-joint")
    second=where[0].parent/"new-profile"
    second.mkdir()
    result={}
    for phase,roots in (("cold",where),("disk",(where[0],second))):
        cli=[a.dotnet,exe,*roots,phase,min(a.rows,12),10,a.period_ms]
        out=subprocess.check_output([str(x) for x in cli],text=True,timeout=60)
        row=json.loads(out.strip().splitlines()[-1])
        expected.setdefault("rigid",row["digest"])
        ensure(row["digest"]==expected["rigid"] and row["diskHits"]==(0 if phase=="cold" else row["rows"]),
               "Rigid fitted vectors, prepared envelope or disk hits changed",row)
        result[phase]=row
    return result


def same_binary_controls(a,exe,root,expected):
    trials=[]
    for repeat in range(a.repeats):
        for label in ("A1","A2"):
            where=run.roots(root,f"same-binary-{repeat}-{label}")
            for mode,hits in (("empty",0),("reopen",a.rows)):
                row=timed(a,exe,"sheet-contact",where)
                verify_worker(row,a.rows,hits,expected)
                active=row["runtime"]["frames"][:row["activeFrames"]]
                trials.append(dict(trial=repeat+1,label=label,mode=mode,firstReadyMs=row["firstReadyMs"],
                    firstFrame=row["firstFrame"],firstId=row["raw"]["readyIds"][0],
                    digest=row["digest"],diskHits=row["diskHits"],peakRssBytes=row["peakRssBytes"],
                    frameColumns=row["runtime"]["columns"],frames=active,
                    submittedToInstalledMs=row["raw"]["installedMs"],ownerFrameMs=row["activeFrameWorkMs"]))
    return trials


def summarize(results):
    report={}
    for version in dict.fromkeys(t["version"] for t in results):
        group=[t["case"] for t in results if t["version"]==version]
        target=report[version]={}
        for phase in group[0]:
            rows=[case[phase] for case in group]
            pooled=target[phase]={"processes":len(rows)}
            def add(name,values):
                pooled[name]=migration_frames.percentiles(values)
            add("peakRssBytes",(r["peakRssBytes"] for r in rows))
            if "activeFrames" in rows[0]:
                add("activeOwnerWallMs",(x for r in rows for x in r["raw"]["ownerFrameWorkMs"][:r["activeFrames"]]))
                add("activeOwnerCpuMs",(x[2] for r in rows for x in r["runtime"]["frames"][:r["activeFrames"]]))
                for name in ("firstReadyMs","allReadyMs","drainedMs","diskHits","peakInProgress"):
                    add(name,(r[name] for r in rows))
                add("peakQueuedWriteBytes",(r["finalQueue"]["PeakBytes"] for r in rows))
            else:
                add("firstVisitsMs",(x for r in rows for x in r["raw"]["backgroundMs"]))
                add("warmVisitsMs",(x for r in rows for x in r["raw"]["warmBackgroundMs"]))
                add("wholeWorkerCpuMs",(r["workerCpuMs"] for r in rows))
                add("elapsedMs",(r["elapsedMs"] for r in rows))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",required=True,type=Path);p.add_argument("--caller",required=True,type=Path)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--output",required=True,type=Path)
    p.add_argument("--repeat-binary",action="store_true",help="Also repeat the same candidate binary twice per trial to characterize cold startup variance.")
    for name,n in (("rows",96),("vertices",256),("period-ms",8),("burst",4),("repeats",3)):
        p.add_argument("--"+name,type=int,default=n)
    a=p.parse_args()
    if min(a.rows,a.period_ms,a.burst,a.repeats)<1 or a.vertices<48 or a.vertices%16:p.error("Use positive counts and whole 16-vertex rings")
    os.environ["FIT_FRAME_TRACE"]="1"
    sdk=subprocess.check_output([a.dotnet,"--version"],text=True).strip()
    with tempfile.TemporaryDirectory(prefix="fit-provider-ab-") as td:
        root=Path(td)
        engine=engine_marker(a.dotnet,root,sdk.split(".")[0])
        meta=dict(baseline=migration_frames.PINS["batched"],engineSha256=hashlib.sha256(engine).hexdigest(),sdk=sdk,os=platform.platform(),
                  rows=a.rows,vertices=a.vertices,burst=a.burst,periodMs=a.period_ms,
                  fixture="Real soft fitter, envelope, managed Part construction and selection receipt with synthetic rings. Panel uses production FitWork and PrepareInstall with a known fixture solver. Native mesh/GPU are stubbed.",
                  inputs={},results=[])
        meta["filesystem"]=subprocess.check_output(["findmnt","-n","-o","FSTYPE","-T",td],text=True).strip() if shutil.which("findmnt") else None
        binaries={}
        for name in ("batched","candidate"):binaries[name],meta["inputs"][name]=artifact(a,root,name,engine)
        digests={}
        for trial in range(a.repeats):
            for direction,order in (("forward",["batched","candidate"]),("reverse",["candidate","batched"])):
                for name in order:
                    label=f"{direction}-{trial+1}-{name}"
                    provider,real_rigid=binaries[name]
                    case=collect(a,provider,root,label)
                    joint=collect_rigid(a,real_rigid,root,label,digests)
                    for k in ("softCold","panelCold"):
                        d=case[k]["digest"]
                        ensure(digests.setdefault(k,d)==d,"Output differs across releases",case[k])
                    meta["results"].append(dict(version=name,order=direction,trial=trial+1,case=case,rigid=joint))
                    stage=a.output.with_suffix(".partial");stage.write_text(json.dumps(meta,separators=(",",":"))+"\n");stage.replace(a.output)
                    print(label,"passed",flush=True)
        # Actual legacy provider and candidate link to the same isolated engine binary.
        # Exercise the ordinary worker in a fresh process against a populated prior install.
        migration={}
        downgrade={}
        for k,mode in (("soft","sheet-contact"),("panel","panel-live")):
            where=run.roots(root,"prior-install-"+k)
            old=timed(a,binaries["batched"][0],mode,where);verify_worker(old,a.rows,0,digests[k+"Cold"])
            next_save=where[0].parent/"next-save";next_save.mkdir()
            new=timed(a,binaries["candidate"][0],mode,(where[0],next_save))
            verify_worker(new,a.rows,a.rows,old["digest"])
            migration[k]=dict(digest=old["digest"],oldCommits=old["committedThisPhase"],newDiskHits=new["diskHits"],
                              newCommits=new["committedThisPhase"],newSolve=new["solved"])
            where=run.roots(root,"new-install-"+k)
            original=timed(a,binaries["candidate"][0],mode,where)
            verify_worker(original,a.rows,0,old["digest"])
            # An older reader can decline an unknown encoding and recompute. A decline
            # must never return a different mesh or prevent the new reader from reopening.
            previous=timed(a,binaries["batched"][0],mode,where)
            verify_worker(previous,a.rows,previous["diskHits"],original["digest"])
            restored=timed(a,binaries["candidate"][0],mode,where)
            verify_worker(restored,a.rows,a.rows,original["digest"])
            downgrade[k]=dict(previousDiskHits=previous["diskHits"],previousRecomputed=previous["solved"],
                              restoredDiskHits=restored["diskHits"],digest=restored["digest"])
        meta["priorInstallCrossVersionReopen"]=migration
        meta["downgradeThenReopen"]=downgrade
        if a.repeat_binary:
            meta["sameCandidateBinary"]=same_binary_controls(a,binaries["candidate"][0],root,digests["softCold"])
        meta["pooled"]=summarize(meta["results"])
        a.output.write_text(json.dumps(meta,separators=(",",":"))+"\n")

if __name__=="__main__":main()
