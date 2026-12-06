"""Run separate traced/normal end-to-end migration trials from frozen cold_owner builds."""
import argparse
import copy
import tempfile
import subprocess
import json
import os
from pathlib import Path
import shutil
import envelope
import slow_frames


import cold_owner as cold
import identity
import migration_frames as migration
import run

HERE=Path(__file__).resolve().parent
UAT=('00096011a00ba23bb57d876812c9c96cce39c1aa','5126839fd92cb984569fc9a7d41723572f21e9ce')
PORT=('756257cd4884f773794bf51d49e8658726d3c7a6','bda3249efd6f4c6be6aa9fc55d3bed89a9ed28ed')

def instrument(a,exe,dest):
    src=Path(exe).parents[3]
    shutil.copytree(src,dest,ignore=shutil.ignore_patterns('bin','obj'))
    shutil.copy2(HERE/'ImportWaitProbe.cs',dest)
    for filename,gate,spacing in [('FitStore.Writer.cs','gate',''),('FitStore.cs','historyLock',''),
            ('FitStore.Legacy.cs','migrationGate',''),('FitCacheDatabaseV2.cs','readerGate',' ')]:
        p=dest/filename;s=p.read_text();pattern=f'lock{spacing}({gate})'
        if pattern not in s:raise ValueError((p,pattern))
        p.write_text(s.replace(pattern,f'using(new global::FramePerf.HeldGate({gate},"monitor.{gate}"))'))
    def change(file,before,after):migration.change(dest/file,before,after)
    change('FramePerf.cs','string mode=args[0];','string mode=args[0]; if(mode=="wait-control")return WaitControl();')
    change('OwnerLatency.cs','measureStudy=true;','measureStudy=true;StartSampling();')
    change('OwnerLatency.cs','frameColumns=new[]{','waits=WaitReport(),frameColumns=new[]{')
    change('FitSqlite.cs','internal void Run(string sql) {','internal void Run(string sql) { using var transaction=global::FramePerf.TransactionTimer(sql);')
    change('FitCacheDatabaseV2.cs','workerOpen.Wait(token);','using(new global::FramePerf.WaitTimer("open-semaphore"))workerOpen.Wait(token);')
    change('FitDiskStorage.cs','taken=mutex.WaitOne(','using(new global::FramePerf.WaitTimer("legacy-mutex"))taken=mutex.WaitOne(')
    change('FitDiskStorage.cs','Monitor.Enter(DatabaseAdmission,ref database);','using(new global::FramePerf.WaitTimer("database-admission"))Monitor.Enter(DatabaseAdmission,ref database);')
    migration.insert(dest,'FitStore.Legacy.cs','void ImportBatch(IEnumerator<string>','using var lane=new global::FramePerf.MarkLane("archive");')
    migration.insert(dest,'FitStore.Legacy.cs','void PrepareLegacyRow(','using var work=new global::FramePerf.WaitTimer("legacy-verify-decode");')
    migration.insert(dest,'FitStore.cs','bool Commit(string key,','using var lane=new global::FramePerf.MarkLane("live-write");')
    migration.insert(dest,'FitStore.cs','byte[]? ReadSheet(string key,FitSlot?','using var lane=new global::FramePerf.MarkLane("live-read");')
    identity.compile_project(a.dotnet,dest/'Runner.csproj')
    return str(next((dest/'bin/Release').glob('net*/Runner.dll')))

def prepare_native(a):
    dest=a.work/'native';dest.mkdir()
    exe,*_=envelope.executable(a,dest,'uat')
    src=exe.parents[3]
    slow_frames.production_part(src,a.caller,UAT[1])
    slow_frames.production_receipt(src,a.caller,UAT[1])
    migration.change(src/"GameFixture.cs","namespace IsoRim { public sealed class Api { } }","")
    marker=next((a.work/'build/marker').rglob('bin/Release/*/IsoRim.dll'))
    shutil.copy2(marker,src/'IsoRim.dll')
    migration.change(src/'Runner.csproj','</Project>','<ItemGroup><Reference Include="IsoRim"><HintPath>IsoRim.dll</HintPath></Reference></ItemGroup></Project>')
    perf=src/'FramePerf.cs'
    migration.change(perf,'var pending=new Queue<int>();var inFlight=new HashSet<int>();',
        'var selections=Enumerable.Range(0,n).Select(i=>new FixtureSelection($"cloth{Def(i)}",body)).ToArray();var pending=new Queue<int>();var inFlight=new HashSet<int>();')
    migration.change(perf,'receipt:()=>receipt);','receipt:()=>selections[id].For(receipt.Slot.Outfit));')
    migration.change(perf,'mode=="sheet-even",0,mode=="sheet-contact"',
        'mode=="sheet-even",0,mode=="sheet-contact"||mode=="sheet-even"')
    identity.compile_project(a.dotnet,src/'Runner.csproj')
    where=run.roots(a.work/'templates','native')
    seed=cold.invoke(a,exe,'sheet-even',where,n=a.rows//2)
    if seed['solved']!=a.rows//2:raise ValueError("Unexpected native seed")
    cold.invoke(a,exe,'maintenance-seed',where)
    return str(exe)

def native_case(a,exe,i,order):
    template=a.work/'templates/native'
    with tempfile.TemporaryDirectory(dir=a.work) as tmp:
        root=Path(tmp)
        shutil.copytree(template,root,dirs_exist_ok=True)
        paths=(root/'install',root/'saves')
        pages=cold.control_pages(paths,'warm')
        row=cold.invoke(a,exe,'sheet-contact',paths)
        known=cold.invoke(a,exe,'sheet-contact',paths)
        archive=cold.invoke(a,exe,'maintenance-verify-original',paths)
        if (row['diskHits'], row['solved'],known['diskHits'],known['committedThisPhase'])!=(a.rows//2,a.rows//2,a.rows,0):
            raise ValueError(("Native read/write population or first reopen mismatch",row['diskHits'],row['solved'],known['diskHits']))
        if archive['verified']!=a.archive_rows or row['digest']!=known['digest']:raise ValueError("Native geometry changed on reopen")
        return dict(variant='uat',trial=i,order=order,ownerMs=row['raw']['ownerFrameWorkMs'][:row['activeFrames']],
            firstReadyMs=row['firstReadyMs'],drainedMs=row['drainedMs'],peakRssBytes=row['peakRssBytes'],
            digest=row['digest'],pages=pages,diskHits=row['diskHits'],solved=row['solved'],verifiedDisk=known['diskHits'],
            reopenedCommits=known['committedThisPhase'],archive=archive)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,required=True);p.add_argument('--core',type=Path,required=True);p.add_argument('--caller',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--dotnet',default='dotnet');p.add_argument('--repeats',type=int,default=3)
    p.add_argument('--probe',action='store_true');p.add_argument('--prepare',action='store_true');p.add_argument('--native-pair',action='store_true')
    p.add_argument('--archive-rows',type=int,default=256)
    a=p.parse_args();a.work=a.work.resolve();a.core=a.core.resolve();a.caller=a.caller.resolve()
    a.rows=96;a.vertices=256;a.burst=4;a.period_ms=8;a.archive_vertices=1024
    a.record_no_overlap=True;a.full_migration=True;a.historical=False;a.original_direct=False;a.first_read_path=False;a.identical_baseline=False
    a.candidate_prefix=False;a.record_hit_shortfall=True;a.maintenance=True;a.light_auto=True;a.baseline_refs=list(PORT)
    run.BASE_CORE,run.BASE_CALLER=UAT
    a.work.mkdir(parents=True,exist_ok=True)
    if a.prepare:
        if a.probe or a.native_pair:p.error('--prepare produces both normal and diagnostic executables')
        bins=cold.build(a);cold.prepare(a,bins);cold.full_provider_migration(a,bins)
        for key,kinds in bins['variants'].items():
            exe=kinds['fullMigration']['exe'];target=a.work/'build'/key/'wait-probe'
            kinds['fullMigration']['probe']=instrument(a,exe,target)
        (a.work/'native-program.txt').write_text(prepare_native(a))
        bins['provenance']={'uatReader':[str(x) for x in UAT],'uatPortControl':list(PORT)}
        (a.work/'migration-bins.json').write_text(json.dumps(bins,indent=2));return
    bins=json.loads((a.work/'migration-bins.json').read_text())
    if a.probe:
        for kinds in bins['variants'].values():kinds['fullMigration']['exe']=kinds['fullMigration']['probe']
        os.environ['FIT_WAIT_PROBE']='1'
        control=json.loads(subprocess.check_output([a.dotnet,bins['variants']['candidate']['fullMigration']['exe'],'wait-control'],text=True))
        if not any(x['site']=='controlled-monitor' and x['role']=='owner' and x['maxMs']>=20 for x in control['groups']):
            raise ValueError('Diagnostic failed to observe a deliberately blocked owner')
        a.output.with_suffix('.control.json').write_text(json.dumps(control))
    native=None
    if a.native_pair:
        if a.probe:p.error('Native comparison uses normal builds')
        native_path=a.work/'native-program.txt'
        native=native_path.read_text()
    cases=[]
    for i in range(a.repeats):
        for order,arms in [('AB',['baseline','candidate']),('BA',['candidate','baseline'])]:
            for arm in arms:
                row=native_case(a,native,i+1,order) if native and arm=="baseline" else cold.stage(a,bins,arm,'automatic',False,'warm',i+1,order)
                cases.append(row)
                a.output.write_text(json.dumps(dict(uat=UAT,baseline=PORT,probe=a.probe,positiveArchiveOverlap=sum(bool(any(r.get('overlapMs',[]))) for r in cases),inputRows=a.rows,archiveRows=a.archive_rows,fixture="actual managed Part, envelope, receipt and store; native V1 has no automatic importer",nativeReceiptScan=False,digestCrossArm=(len({r["digest"] for r in cases})==1),summary={arm:cold.quant([v for r in cases if r["variant"]==arm for v in r["ownerMs"]]) for arm in {r["variant"] for r in cases}},cases=cases)))
                if len({r["digest"] for r in cases})!=1:raise ValueError("Different geometry from identical offered cases")
                if row["variant"]!="uat" and (not row["exactHitMix"] or not row["firstReopenExact"] or
                    row["verifiedArchive"]!=a.archive_rows or row["untrackedSheetWrites"] or row["finalQueue"]["PendingCount"]):
                    raise ValueError("Migration durability or hit mix failed; partial report retained")
                print(i,order,arm,flush=True)

if __name__=='__main__':main()
