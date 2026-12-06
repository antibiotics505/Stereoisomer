"""Compare owner frames during real startup migration, gated direct migration and identical idle controls."""
import argparse
import contextlib
import copy
import io
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
import hashlib

import frames
import maintenance
import run
from envelope import substitute
from slow_frames import keyed_read

HERE=Path(__file__).resolve().parent
PINS={"receiptBaseline":("1070cde389925970edeab80b52c786ef33500730","54a4a6de225d9a012ff1f5b8de5957ad77ab1bed"),
      "earlier":("0595f324c7db3fbe64c6df9b73d07ee444aca186","94cd7cbb3beacb9f222418ff9a38eb7827100b41"),
      "batched":("a74a8de47c26db3edc95cc3553789c74340cca23","4ece315c25fd0fd006dba9a02fa39e930ad2c497"),
      "current":("d81f55789a3fdd6bfe774bc082772075a3882839","2bbc5c3dc566fd1e612e212404677a69dde1ab38")}

def pinned(repo,ref,folder,to):
    to.mkdir()
    data=subprocess.check_output(["git","-C",repo,"archive",ref,folder])
    with tarfile.open(fileobj=io.BytesIO(data)) as ar:ar.extractall(to,filter="data")

def change(path,old,new):
    path.write_text(substitute(path.read_text(),old,new))

def insert(src,file,marker,line):
    p=src/file;s=p.read_text()
    if s.count(marker)!=1:raise RuntimeError("Nonunique benchmark location: "+marker)
    pos=s.index("{",s.index(marker))+1
    p.write_text(s[:pos]+"\n"+line+"\n"+s[pos:])

def scope(src,file,marker,name):
    insert(src,file,marker,'using var detailedFocus=global::FramePerf.FocusStage("'+name+'");')

def enable_light(src):
    light=src/"LightMigration.cs"
    shutil.copy2(HERE/light.name,light)
    if "internal Task StartMigration()" in (src/"FitStore.Legacy.cs").read_text():
        change(light,"lightStore!.StartMigration();","lightTask=lightStore!.StartMigration();")
        change(light,"lightTask=lightStore.FixtureOldMigrationTask();","")
        change(light,"internal Task FixtureOldMigrationTask()=>migration??Task.CompletedTask;","")
    fixture=src/"FramePerf.cs"
    change(fixture,"if(ConfigureMaintenance(args,store))",
           "if(!ConfigureLight(mode,store)&&ConfigureMaintenance(args,store))")
    change(fixture,"while(count<n){\n            double t=Now();",
           "while(count<n){\n            double t=Now(); LightStart();")
    change(fixture,'while(quiet<2){\n            double t=Now();\n            using(Observe("ownerSheetPump"))',
           'while(quiet<2||measureLight&&(frame<48||lightTask is {IsCompleted:false})){\n            double t=Now();\n            using(Observe("ownerSheetPump"))')
    change(fixture,"maintenance?.RecordFrame(frameStart,now);",
           "maintenance?.RecordFrame(frameStart,now); LightWindow(frameStart,now);")
    change(fixture,"maintenance=maintenanceResult,","light=LightReport(),maintenance=maintenanceResult,")
    # Sheet calls and production source bodies have zero span hooks in this build.
    body=fixture.read_text().replace('using(Observe("ownerSheetPump"))','')
    fixture.write_text(substitute(body,'using(Observe(redraw?"ownerSheetRedraw":"ownerSheetFit"))',''))

def enable(src):
    for f in ("SlowFrameCounters.cs","MigrationFocus.cs"):shutil.copy2(HERE/f,src)
    p=src/"FramePerf.cs"
    change(p,"if(ConfigureMaintenance(args,store))","if(!ConfigureFocus(args,store)&&ConfigureMaintenance(args,store))")
    change(p,"while(count<n){\n            double t=Now();","while(count<n){\n            BeforeFocusFrame(); double t=Now(); StartAuto();")
    change(p,"while(quiet<2){\n            double t=Now();\n            using(Observe(\"ownerSheetPump\"))",
           "while(quiet<2||ExtendTail()){\n            BeforeFocusFrame();double t=Now();\n            using(Observe(\"ownerSheetPump\"))")
    change(p,"var now=Now();\n#if MAINTENANCE","var now=Now();AfterFocusFrame(frameStart,now);\n#if MAINTENANCE")
    change(p,"maintenance=maintenanceResult,","focus=FocusReport(),maintenance=maintenanceResult,")
    m=src/"MaintenanceChecks.cs"
    change(m,"maintenance!.Reached(label);","maintenance?.Reached(label);")
    change(m,"if(!maintenanceThread)return label;",
           'if(!maintenanceThread)return readDepth!=0&&label!="sheetReadWorker"?"reader."+label:label;')
    change(m,"Task? work;","Task? work; internal bool FixtureDone=>work?.IsCompleted??true;")
    legacy="FitStore.Legacy.cs"; path=src/legacy
    # Batch workers may run on different pool threads. Each synchronous segment carries
    # its own CPU, runqueue and procfs IO counters; no counter is subtracted across threads.
    text=path.read_text()
    if "void ImportBatch(" in text:
        background="active.Token,background:true" if "ImportGroups(active.Token,background:true)" in text else "active.Token"
        for arguments in ("token",background):
            call=f"ImportGroups({arguments})"
            change(path,f"foreach(var _ in {call})",f"foreach(var _ in global::FramePerf.TrackArchiveGroups({call}))")
        change(src/"MigrationFocus.cs",'using(FocusStage("launchStartMigration"))focusStore!.StartMigration();',
               'using(FocusStage("launchStartMigration"))actualMigration=focusStore!.StartMigration();')
        change(src/"MigrationFocus.cs","actualMigration=focusStore.FixtureMigrationCompletion();","")
        scope(src,"FitCacheDatabaseV2.cs"," ImportBatch(IReadOnlyList<(","sqliteBatchImport")
        if " ImportGeometryBatch(IReadOnlyList<(" in (src/"FitCacheDatabaseV2.cs").read_text():
            scope(src,"FitCacheDatabaseV2.cs"," ImportGeometryBatch(IReadOnlyList<(","sqliteBatchImport")
    else:
        insert(src,legacy,"void MigrateLegacy(){","using var migrationScope=global::FramePerf.ArchiveSegment();")
    marker="void PrepareLegacyRow(" if "void PrepareLegacyRow(" in text else "void ImportOne("
    insert(src,legacy,marker,"global::FramePerf.ObservedImport();")
    sql=src/"FitDiskStorage.cs"
    change(sql,"taken=mutex.WaitOne(TimeSpan.FromMilliseconds(150));",'using(global::FramePerf.Observe("legacyMutexWait"))taken=mutex.WaitOne(TimeSpan.FromMilliseconds(150));')
    for file,marker,label in [
        ("FitDiskStorage.cs","static byte[] Verified(","legacyReadAndDigest"),
        ("FitCacheDatabaseV2.cs","bool WriteWithHistory(","importOrWriteTransaction"),
        ("SheetFitWork59.cs","static void FinishSheet(","finishSheet"),
        ("SheetFitWork59.cs","static Result InstallSheet(","installSheet"),
        ("SheetFitWork59.cs","static void OfferSheet(","offerSheet"),
        ("SheetFitWork59.cs","static Result FitSheet(","captureAndSchedule"),
        ("FitStore.Writer.cs","FitWriteAdmission TryEnqueue(","tryEnqueue"),
        ("ClothingFitCache59.cs","public static string Key(","sheetKey")]:
        scope(src,file,marker,label)
    sheet=src/"SheetFitWork59.cs"
    insert(src,sheet.name," TryReadSheet(SheetInput input,","using var readerRegion=global::FramePerf.EnterSheetRead();")
    body=sheet.read_text()
    if "static Task<FitWriteOutcome> WriteSheet(" in body:
        scope(src,sheet.name,"static Task<FitWriteOutcome> Submit(","submitSheetWrite")
        scope(src,sheet.name,"static Task<FitWriteOutcome> WriteSheet(","writeSheet")
    else:
        scope(src,sheet.name,"Task<FitWriteOutcome> Submit(OutfitKey[] history,","submitSheetWrite")
        scope(src,sheet.name,"internal SheetPublication(FitStore disk,","prepareSheetPublication")
    if "job.Running=RunSheet(input,disk,token);" in body:
        change(sheet,"job.Running=RunSheet(input,disk,token);",'using(global::FramePerf.FocusStage("dispatchRead"))job.Running=RunSheet(input,disk,token);')
    writer=src/"FitStore.Writer.cs"
    if "if(launch)_=Task.Run(Drain);" in writer.read_text():
        change(writer,"if(launch)_=Task.Run(Drain);",'if(launch){using var q=global::FramePerf.FocusStage("dispatchWriter");_=Task.Run(Drain);}')
    store=src/"FitStore.cs"
    raw=store.read_text()
    expr=next(line.strip() for line in raw.splitlines() if line.strip().startswith("public string Id=>"))
    change(store,expr,'public string Id{get{using var q=global::FramePerf.FocusStage("slotId");return '+expr[len("public string Id=>"):-1]+';}}')

def build(a,tmp,version):
    d=tmp/version;d.mkdir()
    opt=copy.copy(a);opt.maintenance=True;opt.source_hashes={}
    if version in PINS:
        opt.core=d/"core";opt.caller=d/"caller";c,r=PINS[version]
        pinned(a.core,c,"SharedCore/Source",opt.core);pinned(a.caller,r,"Source",opt.caller)
    if version=="uat":return run.build(opt,d,baseline=True,frames=True),opt.source_hashes
    exe=run.build(opt,d,frames=True)
    if a.original_direct:return exe,opt.source_hashes
    src=d/"src-candidate"
    if a.light_auto:enable_light(src)
    else:enable(src)
    if a.first_read_path:keyed_read(src)
    result=subprocess.run([a.dotnet,"build",src/"Runner.csproj","-c","Release","-v","quiet","--no-restore","-p:UseSharedCompilation=false"],capture_output=True,text=True)
    if result.returncode:
        raise RuntimeError("\n".join(x for x in (result.stdout+result.stderr).splitlines() if 'error ' in x))
    return exe,opt.source_hashes

def percentiles(values):
    v=sorted(values)
    return dict(n=len(v),**({key:round(v[math.ceil(len(v)*n)-1],5) for key,n in (("p50",.5),("p95",.95),("p99",.99),("max",1.))} if v else {}))

def archive_digest(saves):
    signature=hashlib.sha256()
    for path in sorted(saves.rglob("*.fit")):
        signature.update(path.relative_to(saves).as_posix().encode()+b"\0")
        with path.open("rb") as stream:signature.update(hashlib.file_digest(stream,"sha256").digest())
    return signature.hexdigest()

def summary(r):
    f=r['focus'];active=f['frames'][:r['activeFrames']]
    segments=f['workerSegments']
    original=r['maintenance']
    windows=([(original['maintenanceStartRelativeMs'],original['maintenanceEndRelativeMs'])] if original else
             [(f['launchMs'],f['asyncCompletedMs'])] if f['launchMs'] is not None else [])
    clip=lambda a,b,c,d:max(0,min(b,d)-max(a,c))
    def detail(i):
        frame=active[i];a,b=frame[:2]
        events={}
        for name,x,y,cpu,jit,exc,owner in f['stages']:
            if owner and clip(a,b,x,y)>0:
                bucket=events.setdefault(name,[0.,0.,0.,0.])
                for k,v in enumerate((y-x,exc,cpu,jit)):bucket[k]+=v
        operations={}
        for name,x,y in f['renderOpportunities']:
            if clip(a,b,x,y)>0:operations[name]=operations.get(name,0)+clip(a,b,x,y)
        return {'frame':i,'counters':dict(zip(f['frameColumns'],frame)),
                'scopeColumns':['inclusiveMs','exclusiveMs','cpuMs','jitMs'],'scopeTotals':events,'outerCallWallMs':operations,
                'unscopedOwnerMs':max(0,b-a-sum(operations.values()))}
    order=sorted(range(len(active)),key=lambda i:active[i][2])
    overlapped=[i for i,x in enumerate(active) if any(clip(*x[:2],*w)>0 for w in windows)]
    directWorkers=[i for i,x in enumerate(active) if any(clip(*x[:2],u,v)>0 for u,v,*_ in segments)]
    f.update(activeFrameMs=percentiles(x[2] for x in active),steadyActiveFrameMs=percentiles(x[2] for x in active[1:]),
             fixedFirst24Ms=percentiles(x[2] for x in f['frames'][:24]),
             first384msOwnerWork=percentiles(x[2] for x in f['frames'] if x[0]<384),
             overlappedActiveFrameMs=percentiles(active[i][2] for i in overlapped),
             onWorkerSegmentFrameMs=percentiles(active[i][2] for i in directWorkers),
             activeOwnerWallMs=sum(x[2] for x in active),absoluteWorstFrame=detail(order[-1]),
             p95Frame=detail(order[math.ceil(.95*len(order))-1]),firstFrame=detail(0),
             workerThreadIoDelta={k:sum(s[5][i] for s in segments) for i,k in enumerate(f['ioColumns'])},
             workerThreadCpuMs=sum(s[2] for s in segments),workerThreadRunqueueMs=sum(s[4] for s in segments),
             readWorkerOverlapMs=sum(clip(a,b,*w) for a,b in f['foregroundReadWindows'] for w in windows),
             foregroundReadDuringMs=percentiles(b-a for a,b in f['foregroundReadWindows'] if any(clip(a,b,*w)>0 for w in windows)),
             foregroundReadOutsideMs=percentiles(b-a for a,b in f['foregroundReadWindows'] if not any(clip(a,b,*w)>0 for w in windows)))
    # Preserve only the deep per-operation owner samples; bulk phase timing is tabulated separately.
    f['backgroundScopes']={label:percentiles(b-a for name,a,b,*_,on in f['stages'] if name==label and not on)
                           for label in set(e[0] for e in f['stages'] if not e[-1])}
    f['stages']=[e for e in f['stages'] if e[-1]]
    r['raw'].pop('stageMs',None)

def run_case(a,tmp,name,exe,seed,mode,trial):
    where=run.roots(tmp,f"case-{trial}-{name}-{mode}")
    for case,template in zip(where,seed):shutil.copytree(template,case,dirs_exist_ok=True)
    command={"direct":"sheet-with-migration","automatic":"sheet-focus-auto","control":"sheet-focus-control"}[mode]
    load=frames.pressure(where[0].parent) if a.disk_pressure else contextlib.nullcontext(None)
    with load as pressure:
        r=maintenance.archive_op(a,exe,command,where)
    r['diskPressure']=pressure
    if not a.original_direct and not a.light_auto:summary(r)
    after=maintenance.catalogue(where)
    expected=a.archive_rows if mode!="control" else 0
    with run.connection(next(where[0].rglob("*.sqlite3"))) as db:
        addresses={addr for (addr,) in db.execute("SELECT addr FROM fits WHERE fmt=15")}
    def address(i):
        slot={"Outfit":{"Shape":"shape","OrderedDefs":"layer\ncloth"+str(i)},"Target":"cloth"+str(i),"Context":"standing","Index":1}
        return b"\1"+hashlib.sha256(json.dumps(slot,separators=(",",":")).encode()).digest()
    missing=[i for i in range(a.rows) if address(i) not in addresses]
    if len(missing)+after["activeSheetRows"]!=a.rows:
        raise RuntimeError("Unexpected sheet slot address in synthetic fixture")
    dest=a.output.with_name(a.output.stem+f"-{trial}-{name}-{mode}-incident")
    r['missingDurableSheetIds']=missing
    if missing:
        shutil.copytree(where[0].parent,dest/"closed-store",dirs_exist_ok=True)
        print("DURABILITY",name,mode,trial,missing,r['finalQueue'],flush=True)
        (dest/"measurement.json").write_text(json.dumps(dict(case=r,catalogue=after)))
    if r['count']!=a.rows or after['activeArchiveRows']!=expected or after['externalFitFiles']!=a.archive_rows-expected:
        shutil.copytree(where[0].parent,dest/"closed-store",dirs_exist_ok=True)
        (dest/"measurement.json").write_text(json.dumps(dict(case=r,catalogue=after)))
        raise RuntimeError(f"Incomplete visible stream or archive {name}/{mode}: {after}")
    # Concurrent and serialized lookups start from independent copies of the same closed
    # measurement store. A concurrent fallback solve cannot repair the other verification copy.
    checks={}
    for entry in ("sheet","sheet-sync"):
        check=run.roots(tmp,f"check-{trial}-{name}-{mode}-{entry}")
        for target,source in zip(check,where):shutil.copytree(source,target,dirs_exist_ok=True)
        opened=frames.process(a,exe,entry,check)
        checks[entry]={k:opened[k] for k in ("diskHits","digest","count","solved","committedThisPhase","Failures","firstReadyMs")}
        if opened['digest']!=r['digest'] or opened['count']!=a.rows:
            shutil.copytree(where[0].parent,dest/"closed-store",dirs_exist_ok=True)
            shutil.copytree(exe.parent,dest/"runner",dirs_exist_ok=True)
            (dest/"case.json").write_text(json.dumps(dict(case=r,checks=checks,catalogue=after)))
            raise RuntimeError(f"Restart mismatch {name}/{mode}/{entry}: {checks[entry]}, evidence at {dest}")
        shutil.rmtree(check[0].parent)
    r["durabilityPass"]=not missing and checks["sheet-sync"]["diskHits"]==a.rows
    r["concurrentReopenPass"]=checks["sheet"]["diskHits"]==a.rows
    if not r["durabilityPass"]:
        shutil.copytree(where[0].parent,dest/"closed-store",dirs_exist_ok=True)
        (dest/"incident.json").write_text(json.dumps(dict(case=r,checks=checks,catalogue=after)))
    if expected:
        verified=maintenance.archive_op(a,exe,'maintenance-verify-original',where)['verified']
        if verified!=a.archive_rows:raise RuntimeError("Archive geometry mismatch")
    r['verifiedArchive']=expected;r['expectedInitiallyWarm']=(a.rows+1)//2
    if mode=="control":
        r["legacyArchiveDigestAfterControl"]=archive_digest(where[1])
        if r["legacyArchiveDigestAfterControl"]!=a.fixture_archive_digest:
            raise RuntimeError("Control changed the original archive files")
    r['restartedSheetHits']=checks['sheet']['diskHits'];r['independentReopens']=checks;r['after']=after
    shutil.rmtree(where[0].parent)
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",type=Path,required=True);p.add_argument("--caller",type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--output",type=Path,required=True)
    p.add_argument("--versions",nargs="+",choices=[*PINS,"candidate"],default=["earlier","current","candidate"])
    p.add_argument("--modes",nargs="+",choices=["direct","automatic","control"],default=["direct","automatic","control"])
    p.add_argument("--repeats",type=int,default=3,help="Paired trials per order")
    p.add_argument("--orders",choices=["forward","reverse","both"],default="both")
    p.add_argument("--original-direct",action="store_true",
                   help="Use the unchanged historical maintenance.py executable and gated MigrateLegacy workload only.")
    p.add_argument("--light-auto",action="store_true",
                   help="Measure the actual StartMigration entry and whole update windows without production method, JIT or per-thread probes.")
    p.add_argument("--disk-pressure",action="store_true",
                   help="Rotate writes and real fsyncs on a 2 MiB peer file only around the timed process.")
    p.add_argument("--first-read-path",action="store_true",
                   help="Attribute the first consumed fit by exact key, stage and actual executing thread in a separate diagnostic run.")
    for name,n in (("rows",96),("vertices",256),("burst",4),("period-ms",8),("archive-rows",256),("archive-vertices",1024)):
        p.add_argument("--"+name,type=int,default=n)
    a=p.parse_args();os.environ["FIT_FRAME_TRACE"]="1"
    if sum((a.light_auto,a.original_direct,a.first_read_path))>1:p.error("Choose a single measurement method")
    if a.light_auto:a.modes=[m for m in a.modes if m!="direct"]
    if not a.modes:p.error("Light mode supports automatic and control")
    if a.original_direct:a.modes=["direct"]
    if min(a.rows,a.vertices,a.archive_rows,a.archive_vertices,a.period_ms,a.burst,a.repeats)<1 or a.archive_rows>512:
        p.error("Positive counts are required; UAT seed supports 512 archive records")
    meta={"source":PINS,"candidateCheckoutHeads":[subprocess.check_output(["git","-C",repo,"rev-parse","HEAD"],text=True).strip() for repo in (a.core,a.caller)],
          "estimator":("unmodified maintenance.py" if a.original_direct else
                       "whole owner windows without production scopes" if a.light_auto else "migration focus diagnostics")+
                      (" with peer fsync pressure" if a.disk_pressure else ""),
          "diskPressure":a.disk_pressure,"firstReadPath":a.first_read_path,"lightAuto":a.light_auto,
          "sdk":subprocess.check_output([a.dotnet,'--version'],text=True).strip(),"os":platform.platform(),
          "workload":{k:getattr(a,k) for k in ('rows','vertices','period_ms','burst','archive_rows','archive_vertices','repeats','orders')},
          "hashes":{},"executables":{},"results":[]}
    dirs=["forward","reverse"] if a.orders=="both" else [a.orders]
    with tempfile.TemporaryDirectory(prefix="fit-migration-focus-") as t:
        root=Path(t); binaries={};seeds={}
        meta["filesystem"]=subprocess.check_output(["findmnt","-n","-o","FSTYPE","-T",t],text=True).strip() if shutil.which("findmnt") else None
        uat,_=build(a,root,'uat')
        archive=run.roots(root,'legacy-archive')
        maintenance.archive_op(a,uat,'maintenance-seed',archive)
        a.fixture_archive_digest=meta['legacyArchiveDigest']=archive_digest(archive[1])
        for v in a.versions:
            exe,h=build(a,root,v);binaries[v]=exe;meta["hashes"][v]=h
            meta["executables"][v]=hashlib.sha256(exe.read_bytes()).hexdigest()
            where=run.roots(root,'template-'+v);seeds[v]=where
            frames.process(a,exe,'sheet-even',where,rows=(a.rows+1)//2)
            shutil.copytree(archive[1],where[1],dirs_exist_ok=True)
        digest=None
        for trial in range(a.repeats):
            for order in dirs:
                variants=a.versions if order=='forward' else a.versions[::-1]
                for v in variants:
                    modes=list(a.modes if order=='forward' else a.modes[::-1])
                    shift=trial%len(modes)
                    for mode in modes[shift:]+modes[:shift]:
                        r=run_case(a,root,v,binaries[v],seeds[v],mode,f"{trial}-{order}")
                        if digest not in (None,r['digest']):raise RuntimeError("Geometry differs across revisions")
                        digest=r['digest'];meta["digest"]=digest
                        meta['results'].append(dict(variant=v,mode=mode,order=order,trial=trial+1,case=r))
                        checkpoint=a.output.with_suffix(a.output.suffix+".partial")
                        checkpoint.write_text(json.dumps(meta,separators=(',',':'))+'\n')
                        checkpoint.replace(a.output)
                        print(v,order,trial+1,mode,r['activeFrameWorkMs'],flush=True)

if __name__=="__main__":main()
