"""Paired cold owner, cross-save and automatic V1 fit tests with independent JIT and page controls."""
import argparse
from collections import defaultdict
import copy
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile

import frames
import identity
import maintenance
import migration_frames as migration
import provider_ab
import run

HERE=Path(__file__).resolve().parent
PINS=("1070cde389925970edeab80b52c786ef33500730","54a4a6de225d9a012ff1f5b8de5957ad77ab1bed")
SCENARIOS=("cold","cross","automatic","noMigration")


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def add_study(a,exe,kind,engine):
    src=exe.parents[3]
    shutil.copy2(HERE/"OwnerLatency.cs",src)
    path=src/"FramePerf.cs";s=path.read_text()
    marker="var store=currentStore=ClothingFitCache59.Store;"
    s=s.replace(marker,"ConfigureStudy(mode,verts,period,burst);\n        "+marker+' StoreOpened();\n        if(mode=="audit-records"){Console.WriteLine(JsonSerializer.Serialize(AuditRecords(store)));return 0;}')
    head=r'(while\(count<n\)\{\s*)(BeginRuntimeCounters\(\); )?(double t=Now\(\);)'
    s,n=re.subn(head,lambda m:m[1]+"StudyBegin(); "+(m[2] or "")+m[3],s)
    if n!=1:raise ValueError("Active sheet loop changed")
    s=s.replace("var now=Now();","var now=Now();if(count==0||activeFrames==0)StudyEnd(frameStart,now);",1)
    s=s.replace("mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,","study=StudyReport(),mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,")
    path.write_text(s)
    migration.change(src/"ClothingFitCache59.cs","static ClothingCache.FitStore store;","static ClothingCache.FitStore store; internal static void FixtureDropStore()=>store=null;")
    migration.insert(src,"FitStore.cs","byte[]? ReadSheet(string key,FitSlot?",'using var firstRead=new global::FramePerf.StudySlice("read");')
    migration.insert(src,"FitStore.cs","bool Commit(string key,", 'using var firstWrite=format==15?new global::FramePerf.StudySlice("write"):default;')
    migration.insert(src,"FitStore.Legacy.cs","void ImportBatch(IEnumerator<string>",'using var archiveTime=new global::FramePerf.StudySlice("archive");')
    identity.compile_project(a.dotnet,src/"Runner.csproj","--no-restore")


def build(a):
    d=a.work/"build";d.mkdir(parents=True)
    marker=provider_ab.engine_marker(a.dotnet,d,int(subprocess.check_output([a.dotnet,"--version"],text=True).split(".")[0]))
    pins=a.baseline_refs
    manifest={"baseline":pins,"engine":hashlib.sha256(marker).hexdigest(),"variants":{}}
    for name in ("baseline","candidate"):
        arm=d/name;arm.mkdir(); opt=copy.copy(a)
        if name=="baseline":
            opt.core=arm/"core";opt.caller=arm/"caller"
            migration.pinned(a.core,pins[0],"SharedCore/Source",opt.core)
            migration.pinned(a.caller,pins[1],"Source",opt.caller)
        manifest["variants"][name]={}
        for kind in ("provider","migration"):
            folder=arm/kind;folder.mkdir()
            if kind=="provider":
                exe,_,hashes=provider_ab.artifact(opt,folder,"candidate",marker,sheets_only=True)
            else:
                exe,hashes=migration.build(opt,folder,"candidate")
            src=exe.parents[3]
            if kind=="migration":
                (src/"IsoRim.dll").write_bytes(marker)
                migration.change(src/"GameFixture.cs","namespace IsoRim { public sealed class Api { } }","")
                migration.change(src/"Runner.csproj","</Project>",'<ItemGroup><Reference Include="IsoRim"><HintPath>IsoRim.dll</HintPath></Reference></ItemGroup></Project>')
                identity.compile_project(a.dotnet,src/"Runner.csproj","--no-restore")
            original=folder/"original";shutil.copytree(exe.parent,original)
            add_study(a,exe,kind,marker)
            manifest["variants"][name][kind]=dict(exe=str(exe),digest=digest(exe),historical=str(original/exe.name),historicalSha256=digest(original/exe.name),production=hashes)
    v=d/"v1";v.mkdir()
    exe,_=migration.build(a,v,"uat")
    manifest["uat"]=str(exe);(d/"binaries.json").write_text(json.dumps(manifest,indent=2))
    return manifest


def visibility_control(a,bins):
    # Both arms use the current storage, solver and receipt code. Only the visibility
    # selector and its public rules class differ, taken verbatim from the pinned arm.
    if a.historical or a.scenarios!=["cross"]:
        raise ValueError("Visibility control requires diagnostic cross-save only")
    base=bins["variants"]["baseline"]["provider"]
    current=bins["variants"]["candidate"]["provider"]
    src=Path(current["exe"]).parents[3];old=Path(base["exe"]).parents[3]
    dest=a.work/"build"/"visibility-off"
    if not dest.exists():
        shutil.copytree(src,dest,ignore=shutil.ignore_patterns("bin","obj"))
        shutil.copy2(old/"ApparelVisualRules59.cs",dest)
        def forward(folder):
            lines=[s for s in (folder/"FixtureReceipt.cs").read_text().splitlines() if "static string[] VisibleIds" in s]
            if len(lines)!=1:raise RuntimeError("Visibility forwarder moved")
            return lines[0]
        migration.change(dest/"FixtureReceipt.cs",forward(src),forward(old))
        identity.compile_project(a.dotnet,dest/"Runner.csproj")
    off=dest/Path(current["exe"]).relative_to(src)
    base.update(current,exe=str(off),digest=digest(off))
    # Same candidate seed/serialization for both arms.
    bins["visibilityOnly"]=True

def full_provider_migration(a,bins):
    # Keep historical light arms intact. This extra executable combines the same
    # migration arrival policy with actual GarmentEnvelope, managed Part and receipt.
    for name,kinds in bins["variants"].items():
        current=kinds["provider"];src=Path(current["exe"]).parents[3]
        dest=a.work/"build"/name/"full-migration"
        if not dest.exists():
            shutil.copytree(src,dest,ignore=shutil.ignore_patterns("bin","obj"))
            light=dest/"LightMigration.cs";shutil.copy2(HERE/light.name,light)
            migration.change(light,"internal Task FixtureOldMigrationTask()=>migration??Task.CompletedTask;","")
            migration.change(light,"lightStore!.StartMigration();","lightTask=lightStore!.StartMigration();")
            migration.change(light,"lightTask=lightStore.FixtureOldMigrationTask();","")
            f=dest/"FramePerf.cs"
            migration.change(f,"if(ConfigureMaintenance(args,store))",
                'if(!ConfigureLight(mode.Replace("sheet-real-","sheet-focus-"),store)&&ConfigureMaintenance(args,store))')
            migration.change(f,"StudyBegin(); BeginRuntimeCounters(); double t=Now();",
                "StudyBegin(); BeginRuntimeCounters(); double t=Now(); LightStart();")
            migration.change(f,"maintenance=maintenanceResult,","light=LightReport(),maintenance=maintenanceResult,")
            migration.change(f,"maintenance?.RecordFrame(frameStart,now);","maintenance?.RecordFrame(frameStart,now); LightWindow(frameStart,now);")
            migration.change(f,'mode=="sheet-even",0,mode is "sheet-contact" or "sheet-ram"',
                'mode is "sheet-even" or "sheet-real-even",0,mode.StartsWith("sheet-real-")||mode is "sheet-contact" or "sheet-ram"')
            migration.change(dest/"OwnerLatency.cs",'contact:mode=="sheet-contact"',
                'contact:mode=="sheet-contact"||mode.StartsWith("sheet-real-")')
            identity.compile_project(a.dotnet,dest/"Runner.csproj")
        exe=dest/Path(current["exe"]).relative_to(src)
        kinds["fullMigration"]={**current,"exe":str(exe),"digest":digest(exe)}
        template=a.work/"templates"/(name+"-fullMigration")
        if not template.exists():
            roots=run.roots(a.work/"templates",template.name)
            r=invoke(a,exe,"sheet-real-even",roots,n=(a.rows+1)//2)
            if r["solved"]!=(a.rows+1)//2:raise ValueError("Full migration mixed seed failed")

def control_pages(roots,policy):
    page=os.sysconf("SC_PAGE_SIZE")
    libc=ctypes.CDLL(None,use_errno=True)
    libc.mmap.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_longlong]
    libc.mmap.restype=ctypes.c_void_p
    def resident(fd,n):
        addr=libc.mmap(None,n,0,2,fd,0)
        if addr in (None,ctypes.c_void_p(-1).value):raise OSError(ctypes.get_errno(),"mmap")
        count=(n+page-1)//page; bits=(ctypes.c_ubyte*count)()
        try:
            if libc.mincore(ctypes.c_void_p(addr),ctypes.c_size_t(n),bits):raise OSError(ctypes.get_errno(),"mincore")
            return sum(x&1 for x in bits),count
        finally:libc.munmap(ctypes.c_void_p(addr),ctypes.c_size_t(n))
    unhandled=None;before=after=total=files=0
    for root in roots:
        for path in root.rglob("*"):
            if not path.is_file():continue
            size=path.stat().st_size
            if not size:continue
            with path.open("rb",buffering=0) as fp:
                fd=fp.fileno();files+=1
                try:
                    b,count=resident(fd,size);before+=b;total+=count
                    if policy=="evict":
                        os.fsync(fd);os.posix_fadvise(fd,0,0,os.POSIX_FADV_DONTNEED)
                    else:
                        while fp.read(1024*1024):pass
                    after+=resident(fd,size)[0]
                except (OSError,AttributeError) as e:unhandled=str(e)
    return dict(mode=policy,files=files,pages=total,residentBefore=before,residentAfter=after,error=unhandled)


def invoke(a,exe,mode,paths,*,study=False,prime=False,n=None):
    cmd=frames.argv(a,exe,mode,paths,rows=n)
    if mode.startswith("maintenance-") or mode.startswith("sheet-focus"):
        cmd.extend([str(a.archive_rows),str(a.archive_vertices)])
    env=dict(os.environ,FIT_FRAME_TRACE="1",FIT_STUDY=str(int(study)),FIT_PRIME=str(int(prime)))
    proc=subprocess.run(cmd,env=env,text=True,capture_output=True,timeout=150)
    if proc.returncode:raise RuntimeError(f"{mode} failed: {proc.stderr[-1800:]} {proc.stdout[-200:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def prepare(a,bins):
    templates=a.work/"templates";templates.mkdir()
    v1=run.roots(templates,"v1");invoke(a,bins["uat"],"maintenance-seed",v1)
    expected={}
    for name,kinds in bins["variants"].items():
        expected[name]={}
        for kind,arm in kinds.items():
            dest=run.roots(templates,name+"-"+kind);rows=a.rows if kind=="provider" else (a.rows+1)//2
            seed=invoke(a,arm["exe"],"sheet-contact" if kind=="provider" else "sheet-even",dest,n=rows)
            if seed["count"]!=rows or seed["solved"]!=rows:raise ValueError("Bad seed")
            expected[name][kind]=seed["digest"]
    (templates/"expected.json").write_text(json.dumps(expected))
    return expected


def quant(values):
    return migration.percentiles(values)


def stage(a,bins,name,scenario,prime,policy,trial,order):
    kind="provider" if scenario in ("cold","cross") else "fullMigration" if a.full_migration else "migration"
    exe=bins["variants"][name][kind]["exe"]
    cases_dir=a.work/"cases";cases_dir.mkdir(exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=f"{trial}.{order}.{name}.{scenario}.{prime}.{policy}.",dir=cases_dir))
    install=tmp/"install";install.mkdir();save=tmp/"new-profile";save.mkdir()
    templates=a.work/"templates"
    if scenario!="cold":
        shutil.copytree(templates/(("baseline" if a.identical_baseline else "candidate" if bins.get("visibilityOnly") else name)+"-"+kind)/"install",install,dirs_exist_ok=True)
    if a.candidate_prefix and name=="candidate":
        path=install/"ClothingFitCache59"/"fits.sqlite3"
        subprocess.run([sys.executable,str(HERE.parent/"fit-cache-maintenance"/"compact_store.py"),str(path),"--layout","prefix"],check=True,stdout=subprocess.DEVNULL)
        with run.connection(path) as db:
            if db.execute("PRAGMA user_version").fetchone()[0]!=3:raise ValueError("Candidate template was not converted")
    if kind!="provider":
        shutil.copytree(templates/"v1"/"saves",save,dirs_exist_ok=True)
    pages=control_pages((install,save),policy)
    mode={"cold":"sheet-contact","cross":"sheet-contact","automatic":"sheet-focus-auto","noMigration":"sheet-focus-control"}[scenario]
    if kind=="fullMigration":mode=mode.replace("sheet-focus-","sheet-real-")
    measuredExe=bins["variants"][name][kind]["historical"] if a.historical else exe
    row=invoke(a,measuredExe,mode,(install,save),study=not a.historical,prime=prime)
    hits={"cross":a.rows,"cold":0,"automatic":(a.rows+1)//2,"noMigration":(a.rows+1)//2}[scenario]
    exact_mix=(row["count"],row["diskHits"],row["solved"])==(a.rows,hits,a.rows-hits)
    recomputed=(row["count"]==a.rows and row["diskHits"]<hits and row["diskHits"]+row["solved"]==a.rows)
    if not exact_mix and not (a.record_hit_shortfall and recomputed):
        raise ValueError(("Wrong solve/hit mix",name,scenario,prime,{k:row[k] for k in ("count","diskHits","solved","ramHits")}))
    check_profile=tmp/"verify-profile";check_profile.mkdir()
    # Verify in a fresh process and a second profile before receipt enumeration can import anything.
    known=invoke(a,exe,"sheet-contact" if kind!="migration" else "sheet-sync",(install,check_profile))
    def reopen_stats(attempt):
        return {k:attempt[k] for k in ("diskHits","solved","Failures","digest","committedThisPhase","finalQueue")}
    reopens=[reopen_stats(known)]
    first_reopen_exact=known["diskHits"]==a.rows and known["solved"]==0 and known["committedThisPhase"]==0
    if not first_reopen_exact and a.record_hit_shortfall:
        # Persist this failed gate; a recovered trial is not evidence of an exact first reopen.
        retry=tmp/"verify-again";retry.mkdir()
        known=invoke(a,exe,"sheet-contact" if kind!="migration" else "sheet-sync",(install,retry))
        reopens.append(reopen_stats(known))
    if (known["diskHits"]!=a.rows or known["solved"] or known["committedThisPhase"] or
            any(x["digest"]!=row["digest"] for x in reopens)):
        (tmp/"reopen-failure.json").write_text(json.dumps(dict(original=row,attempts=reopens)))
        raise ValueError(("Reopen verification failed",scenario,reopens,str(tmp)))
    narchive=a.archive_rows if scenario=="automatic" else 0
    if narchive and invoke(a,exe,"maintenance-verify-original",(install,check_profile))["verified"]!=narchive:
        raise ValueError("Archive failed to decode")
    receipts=invoke(a,exe,"audit-records",(install,check_profile))
    if receipts["count"]!=a.rows+narchive or receipts["unsupported"]:raise ValueError("Lost receipts")
    old=len(list(save.rglob("*.fit")))
    if old!=(a.archive_rows if scenario=="noMigration" else 0):raise ValueError("Unexpected external files")
    fs=row["raw"]["ownerFrameWorkMs"][:row["activeFrames"]]
    overlap=[]
    if not a.historical:
        s=row["study"];active=s["frames"][:row["activeFrames"]]
        if len(active)!=row["activeFrames"] or not active:raise ValueError("Incomplete owner timing")
        if any(abs(e-b-v)>1e-7 for (b,e,*_),v in zip(active,fs)):raise ValueError("Frame windows no longer match owner work")
        segments=s["archiveSegments"]
        overlap=[sum(max(0,min(e,y)-max(b,x)) for x,y,*_ in segments) for b,e,*_ in active]
        if narchive and not sum(overlap) and not getattr(a,"record_no_overlap",False):raise ValueError("Archive did not actually overlap owner work")
    retained={k:row[k] for k in ("digest","firstReadyMs","firstPresentOpportunityMs","firstFrame","activeFrames","allReadyMs","drainedMs",
        "peakRssBytes","allocatedBytes","diskHits","solved","ramHits","peakUnadmitted","peakInProgress","afterOfferQueue","finalQueue","untrackedSheetWrites",
        "Failures")}
    retained["study"]=row.get("study")
    if "light" in row:
        light=row["light"] or {}
        retained["light"]={k:v for k,v in light.items() if k!="windows"}
        if light.get("launchMs") is not None:
            retained["light"]["lifetimeOwnerMs"]=[e-b for b,e in light["windows"][:row["activeFrames"]]
                if min(e,light["completedMs"])>max(b,light["launchMs"])]

    retained.update(reopenAttempts=reopens,firstReopenExact=first_reopen_exact,expectedDiskHits=hits,exactHitMix=exact_mix,ownerMs=fs,overlapMs=overlap,receiptAudit=receipts,verifiedDisk=known["diskHits"],verifiedArchive=narchive,
                    fileCache=pages,variant=name,scenario=scenario,prime=prime,policy=policy,order=order,trial=trial)
    if retained["untrackedSheetWrites"] or retained["finalQueue"]["Failed"]:raise ValueError(("Non-durable live rows",retained["untrackedSheetWrites"],retained["finalQueue"],retained["Failures"]))
    shutil.rmtree(tmp)
    return retained


def summary(cases):
    by=defaultdict(list)
    for c in cases:by[(c["scenario"],c["prime"],c["policy"],c["variant"])].append(c)
    result={}
    for (scene,prime,policy,arm),rows in by.items():
        if rows[0]["study"] is None:
            result["/".join((scene,"original",policy,arm))]={
                "pooledActive":quant([v for r in rows for v in r["ownerMs"]]),
                "first24Ms":quant([v for r in rows for v in r["ownerMs"][:24]]),
                "firstOwnerMs":quant([r["ownerMs"][0] for r in rows]),
                "firstReadyMs":quant([r["firstReadyMs"] for r in rows]),
                "individualRuns":[dict(order=r["order"],trial=r["trial"],active=quant(r["ownerMs"]),
                    fixedFirst24=quant(r["ownerMs"][:24]),firstReadyMs=r["firstReadyMs"]) for r in rows]}
            continue
        windows=[f for r in rows for f in r["study"]["frames"][:r["activeFrames"]]]
        metrics={"ownerMs":[e-b for b,e,*_ in windows],"ownerAfterFirstFrameMs":[v for r in rows for v in r["ownerMs"][1:]],
            "first24Ms":[v for r in rows for v in r["ownerMs"][:24]],
            "firstOwnerMs":[r["ownerMs"][0] for r in rows],"ownerCpuMs":[f[2] for f in windows],
            "ownerRunqueueMs":[f[3] for f in windows],"ownerJitMs":[f[4] for f in windows],
            "firstOwnerJitMs":[r["study"]["frames"][0][4] for r in rows],
            "processJitMs":[f[5] for f in windows],"gcPauseMs":[f[6] for f in windows],
            "firstStoreMs":[r["study"]["firstStoreAccessorMs"] for r in rows],
            "firstIncludingStoreAndSetupMs":[r["study"]["firstReadyFromStoreAccessorMs"] for r in rows],
            "firstReadWorkerMs":[o["read"][1]-o["read"][0] for r in rows if "read" in (o:=r["study"]["firstStoreOps"])],
            "firstWriteWorkerMs":[o["write"][1]-o["write"][0] for r in rows if "write" in (o:=r["study"]["firstStoreOps"])],
            "firstCommitEndMs":[o["write"][1] for r in rows if "write" in (o:=r["study"]["firstStoreOps"])],
            "overlapOwnerMs":[v for r in rows for v,t in zip(r["ownerMs"],r["overlapMs"]) if t>0],
            "overlapFrames":[sum(t>0 for t in r["overlapMs"]) for r in rows],
            "archiveWallMs":[r["light"]["completedMs"]-r["light"]["launchMs"] for r in rows if r.get("light",{}).get("completedMs") is not None],
            **{k:[r[k] for r in rows] for k in ("firstReadyMs","firstPresentOpportunityMs","allReadyMs","drainedMs","peakRssBytes")}}
        result["/".join((scene,"primed" if prime else "fresh",policy,arm))]={
            **{k:quant(v) for k,v in metrics.items()},
            "individualRuns":[dict(order=r["order"],trial=r["trial"],active=quant(r["ownerMs"]),
                fixedFirst24=quant(r["ownerMs"][:24]),firstReadyMs=r["firstReadyMs"]) for r in rows]}
    return result


def public_worker_cases(a,bins):
    result=[]
    for trial in range(a.repeats):
        for order in ("forward","reverse"):
            for arm in (("baseline","candidate") if order=="forward" else ("candidate","baseline")):
                exe=bins["variants"][arm]["provider"]["historical"]
                with tempfile.TemporaryDirectory(dir=a.work) as tmp:
                    roots=run.roots(Path(tmp),"public-worker")
                    first=invoke(a,exe,"micro-write",roots)
                    before=provider_ab.fingerprints(roots)
                    same=invoke(a,exe,"micro-repeat",roots)
                    after=provider_ab.fingerprints(roots)
                    pages=control_pages(roots,"evict")
                    read=invoke(a,exe,"micro-read",roots)
                    if first["commits"]!=a.rows or same["commits"] or before!=after or read["hits"]!=a.rows*4:
                        raise ValueError("Public first/repeated write or restart failed")
                    result.append(dict(trial=trial+1,order=order,arm=arm,firstWrite=first,duplicate=same,read=read,
                                       repeatFilesIdentical=before==after,fileCache=pages))
    (a.output or a.work/"worker.json").write_text(json.dumps(result,separators=(",",":")))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",type=Path,required=True);p.add_argument("--caller",type=Path,required=True)
    p.add_argument("--work",type=Path,required=True);p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--build-only",action="store_true");p.add_argument("--reuse-build",action="store_true")
    p.add_argument("--baseline-refs",nargs=2,default=PINS,metavar=("CORE_SHA","CALLER_SHA"),help="Exact frozen public pair for comparison")
    p.add_argument("--identical-baseline",action="store_true",help="A/A noise control: both labels run the pinned binaries against cloned pinned seed databases")
    p.add_argument("--record-hit-shortfall",action="store_true",help="Retain every fully delivered but unexpectedly recomputed row as a failed hit mix; continue strict reopen and history audits")
    p.add_argument("--candidate-prefix",action="store_true",help="Convert only the staged candidate full-provider migration seed to opt-in schema 3 before page control")
    p.add_argument("--full-migration",action="store_true",help="Use actual public GarmentEnvelope and receipt instead of the historical light surrogate")
    p.add_argument("--public-worker",action="store_true",help="Supplementary true cold/repeat/read public FitStore calls on a worker")
    p.add_argument("--visibility-control",action="store_true",help="Both arms use current storage and differ only in provider visibility resolution")
    p.add_argument("--historical",action="store_true",help="Run the pre-instrumentation gate executables with their original estimator")
    p.add_argument("--output",type=Path);p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--scenarios",nargs="+",choices=SCENARIOS,default=list(SCENARIOS))
    p.add_argument("--controls",choices=("primary","factorial","primed"),default="factorial")
    p.add_argument("--orders",choices=("both","forward","reverse"),default="both")
    for k,n in (("rows",96),("vertices",256),("burst",4),("period-ms",8),("archive-rows",256),("archive-vertices",1024)):p.add_argument("--"+k,type=int,default=n)
    a=p.parse_args();a.core=a.core.resolve();a.caller=a.caller.resolve();a.work=a.work.resolve()
    if a.historical and a.controls!="primary":p.error("Historical timing requires fresh processes (--controls primary)")
    if platform.system()!="Linux" or not Path("/proc/thread-self/schedstat").is_file():
        p.error("Linux thread CPU, schedstat, mincore and fadvise are required for these measured controls")
    a.maintenance=True;a.light_auto=True;a.original_direct=False;a.first_read_path=False
    bins=json.loads((a.work/"build/binaries.json").read_text()) if a.reuse_build else build(a)
    if not a.reuse_build:prepare(a,bins)
    if a.identical_baseline:
        if a.visibility_control:p.error("Choose one ablation")
        bins["variants"]["candidate"]=copy.deepcopy(bins["variants"]["baseline"])
    if a.visibility_control:visibility_control(a,bins)
    if a.candidate_prefix and not a.full_migration:p.error("--candidate-prefix requires --full-migration")
    if a.full_migration:
        if a.historical or set(a.scenarios)-{"automatic","noMigration"}:p.error("Use diagnostic automatic/noMigration for full provider migration")
        full_provider_migration(a,bins)
    if a.build_only:return
    if a.public_worker:return public_worker_cases(a,bins)
    expected=json.loads((a.work/"templates/expected.json").read_text())
    orders=["forward","reverse"] if a.orders=="both" else [a.orders]
    conditions=[]
    for scene in a.scenarios:
        primary="evict" if scene=="cross" else "warm"
        choices=[(0,primary)] if a.controls=="primary" else [(1,primary)] if a.controls=="primed" else (
            [(prime,policy) for prime in (0,1) for policy in (("evict","warm") if scene in ("cross","automatic") else (primary,))])
        conditions.extend((scene,prime,policy) for prime,policy in choices)
    cases=[];oracles={}
    out=a.output or a.work/"timings.json"
    for trial in range(a.repeats):
        for order in orders:
            rotated=conditions[trial%len(conditions):]+conditions[:trial%len(conditions)]
            for scene,prime,policy in rotated if order=="forward" else reversed(rotated):
                for name in ("baseline","candidate") if order=="forward" else ("candidate","baseline"):
                    r=stage(a,bins,name,scene,prime,policy,trial+1,order)
                    key="provider" if scene in ("cold","cross") else scene
                    signature=(r["digest"],r["receiptAudit"]["digest"])
                    if oracles.setdefault(key,signature)!=signature:raise ValueError("Verified geometry/receipt mismatch")
                    if key=="provider" and r["digest"]!=expected[name]["provider"]:raise ValueError("Unexpected geometry")
                    cases.append(r)
                    report=dict(failedFirstReopen=sum(not x["firstReopenExact"] for x in cases),failedHitMix=sum(not x["exactHitMix"] for x in cases),candidatePrefix=a.candidate_prefix,baseline=bins["baseline"],identicalBaseline=a.identical_baseline,fullProviderMigration=a.full_migration,visibilityAblation=bool(bins.get("visibilityOnly")),binaries={k:{t:dict(digest=arm["digest"],historicalSha256=arm["historicalSha256"]) for t,arm in v.items()} for k,v in bins["variants"].items()},engine=bins["engine"],runtime=platform.platform(),
                        workload=dict(rows=a.rows,vertices=a.vertices,burst=a.burst,periodMs=a.period_ms,
                                      legacyRows=a.archive_rows,legacyVertices=a.archive_vertices),summary=summary(cases),cases=cases)
                    pending=out.with_suffix(".partial");pending.write_text(json.dumps(report,separators=(",",":")));pending.replace(out)
                    print(trial+1,order,name,scene,prime,policy,quant(r["ownerMs"])["p95"],r["firstReadyMs"],flush=True)


if __name__=="__main__":main()
