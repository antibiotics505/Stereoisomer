"""Measure the public low-reuse foreground handoff, its allocations and result ownership."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import cold_owner
import corpus_ledger
import envelope
import foreground_tail
import frames
import identity
import layer_lifetime
import provider_ab
import run
import slow_frames
import storage_corpus

HERE=Path(__file__).resolve().parent
BASE_CORE="00096011a00ba23bb57d876812c9c96cce39c1aa"
BASE_CALLER="5126839fd92cb984569fc9a7d41723572f21e9ce"

def export_contours(a):
    folder=a.manifest.parent.resolve()
    if a.manifest.name!="manifest.json" or folder.exists() and any(folder.iterdir()):
        raise ValueError("Select manifest.json inside a new empty contour directory")
    folder.mkdir(parents=True,exist_ok=True)
    stage=a.work/"contour-producer"
    stage.mkdir()
    opt=copy.copy(a);opt.source_hashes={}
    dll,solver,_=envelope.executable(opt,stage,"candidate")
    storage_corpus.build_entry(opt,dll,"CorpusSheets")
    subprocess.run([a.dotnet,dll,folder,"1",str(a.prepare_contours)],check=True)
    corpus_ledger.manifest(folder,dict(sweepSamplesPerSolver=a.prepare_contours,solver=solver,sourceHashes=opt.source_hashes))

def add_witness(src):
    shutil.copy2(HERE/"AllocationWitness.cs",src)
    points=[("ClothingFitCache59.cs","public static string Fingerprint(",0),
            ("GameFixture.cs","internal Part(Part source,Vector3[] fitted,",1),
            ("GarmentEnvelope59.cs","GarmentEnvelope59(Vector3[] v,int[] tri,bool? coveredTailRoot,",2),
            ("SheetFitWork59.cs"," TryReadSheet(SheetInput input,",3),
            ("SheetFitWork59.cs","static SheetAnswer ComputeSheet(",4),
            ("AutomaticClothingFit59.cs","public static Result Fit(",5)]
    for file,marker,index in points:
        path=src/file
        if not path.is_file():continue
        s=path.read_text()
        if s.count(marker)!=1:raise ValueError(f"Ambiguous allocation probe {file}: {marker}")
        pos=s.index("{",s.index(marker))+1
        path.write_text(s[:pos]+f"\nusing var measuredAllocationScope=new global::AllocationWitness.Scope({index});\n"+s[pos:])
    perf=src/"FramePerf.cs"
    provider_ab.change(perf,'var store=currentStore=ClothingFitCache59.Store;','AllocationWitness.Start();var store=currentStore=ClothingFitCache59.Store;')
    provider_ab.change(perf,'sheetValues[id]=(r.Part.basis,r.Part.normals);','AllocationWitness.Track(r);sheetValues[id]=(r.Part.basis,r.Part.normals);')
    provider_ab.change(perf,'string digest=Digest(n);','string digest=Digest(n);var allocationWitness=AllocationWitness.Report();')
    provider_ab.change(perf,'mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,','allocationWitness,mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,')

def build(a,label,engine):
    stage=a.work/label
    stage.mkdir()
    opt=copy.copy(a)
    opt.source_hashes={}
    if label=="uat":
        run.BASE_CORE,run.BASE_CALLER=BASE_CORE,BASE_CALLER
        exe,_=slow_frames.version(opt,stage/"provider","uat")
    else:
        if label=="port":
            opt.core=a.port_core
            opt.caller=a.port_caller
        exe,_,_=provider_ab.artifact(opt,stage,"candidate",engine,sheets_only=True)
    raw=dict(exe=str(exe))
    dest=Path(foreground_tail.variant(a,raw,label,nonidentity=True))
    add_witness(dest.parents[3])
    if a.layered:layer_lifetime.attach(dest.parents[3],opt.caller,BASE_CALLER if label=='uat' else None)
    identity.compile_project(a.dotnet,dest.parents[3]/'Runner.csproj','--no-restore')
    return str(dest)

def endpoint(a,exe,install,save,diagnostic=False,serial=False):
    invocation=frames.argv(a,exe,"sheet-contact",(install,save))
    env=dict(os.environ,FIT_FRAME_TRACE="1",FIT_RECEIPT="public",FIT_SERIAL_HISTORY="1" if serial else "0",
             FIT_ALLOCATION_WITNESS="1" if diagnostic else "0")
    result=subprocess.run(invocation,env=env,text=True,capture_output=True,timeout=120)
    if result.returncode:raise RuntimeError(result.stderr+"\n"+result.stdout[-2000:])
    return json.loads(result.stdout.splitlines()[-1])

def measure(a,binaries):
    rows=[]
    witnesses=json.loads((a.work/"variants"/"candidate"/"witnesses.json").read_text())[:a.rows]
    sha=hashlib.sha256()
    for w in witnesses:sha.update((a.manifest.parent/w["result"]).read_bytes())
    expected=sha.hexdigest()
    frozen={}
    for arm,exe in binaries.items():
        install=a.work/"seed"/arm/"install";save=install.parent/"save"
        install.mkdir(parents=True,exist_ok=True);save.mkdir(exist_ok=True)
        source=a.opt_in if arm=="prefix" else a.background
        if source and arm!="uat":
            db=foreground_tail.dbpath(install)
            db.parent.mkdir(exist_ok=True);shutil.copyfile(source,db)
        seed=endpoint(a,exe,install,save,serial=True)
        if arm!="uat":frozen[arm]=foreground_tail.hashfile(foreground_tail.dbpath(install))
        if seed['count']!=a.rows or seed['solved']!=a.rows or seed['diskHits'] or seed['digest'].lower()!=expected:
            raise ValueError(f'{arm}: expected fresh independent solver output')
    for rep in range(a.repeats):
        for order in ('AB','BA'):
            for cond in ('empty','cold','warm','foreign-profile'):
                for arm in (binaries if order=='AB' else reversed(binaries)):
                    with tempfile.TemporaryDirectory(dir=a.work,prefix='active-') as td:
                        d=Path(td);s=a.work/"seed"/arm
                        install=d/"install";save=d/"save"
                        if cond=='empty':
                            install.mkdir();save.mkdir()
                        else:
                            # A verified hit never changes the installation. Keep the
                            # same closed million-file inode for all page residency controls.
                            install=s/"install"
                            if cond=='foreign-profile':save.mkdir()
                            else:save=s/'save' # The same player's real SaveDataFolderPath across process restarts.
                        pages=cold_owner.control_pages((install,save),'evict' if cond=='cold' else 'warm')
                        if pages['error'] or pages['residentAfter']!=(0 if cond=='cold' else pages['pages']):raise ValueError(f"Unexpected page residency: {pages}")
                        r=endpoint(a,binaries[arm],install,save)
                        hits=0 if cond=='empty' or cond=='foreign-profile' and arm=='uat' else a.rows
                        check(r,hits,expected,a.rows)
                        rows.append(record(r,arm,cond,pages,order,rep))
                        a.output.write_text(json.dumps(dict(runs=rows,digest=expected),separators=(',',':')))
    finish(a,binaries,rows,expected,frozen)

def finish(a,binaries,rows,expected,frozen):
    traces=[]
    for arm,exe in binaries.items():
        for repeat in range(2):
            s=a.work/'seed'/arm
            cold_owner.control_pages((s/'install',s/'save'),'warm')
            r=endpoint(a,exe,s/'install',s/'save',True)
            check(r,a.rows,expected,a.rows)
            traces.append(dict(arm=arm,trial=repeat+1,counts=r['allocationWitness'],layerLifetime=r.get('layerLifetime')))
            if a.layered:
                life=r['layerLifetime'];remain=1 if arm in ('candidate','prefix') else a.rows
                wanted=dict(selections=a.rows,shared=a.rows,activeParts=a.rows,activeSurfaces=a.rows,sameParts=a.rows,sameSurfaces=a.rows,
                    heldShare=True,menuStops=2,switchedParts=remain,switchedSurfaces=remain,releasedParts=0 if remain==1 else remain,
                    releasedSurfaces=0 if remain==1 else remain)
                if life!=wanted:raise ValueError(f'{arm}: unexpected lifetime observation: {life}')
    for arm,h in frozen.items():
        if foreground_tail.hashfile(foreground_tail.dbpath(a.work/'seed'/arm/'install'))!=h:
            raise ValueError('A verified hit run changed the stored database')
    a.output.write_text(json.dumps(dict(runs=rows,diagnostic=traces,digest=expected,frozenStoreHashes=frozen,
        backgroundHash=foreground_tail.hashfile(a.background) if a.background else None,
        optInHash=foreground_tail.hashfile(a.opt_in) if a.opt_in else None),separators=(',',':')))

def provenance(exes,manifest):
    programs={}
    for arm,exe in exes.items():
        dll=Path(exe)
        programs[arm]=dict(runnerSHA256=foreground_tail.hashfile(dll),
            compiledSources={f.name:foreground_tail.hashfile(f) for f in sorted(dll.parents[3].glob("*.cs"))})
    return dict(witnessManifest=foreground_tail.hashfile(manifest),
        uat=[BASE_CORE,BASE_CALLER],programs=programs)

def check(r,hits,expected,rows):
    if r['count']!=rows or r['diskHits']!=hits or r['solved']!=rows-hits or r['digest'].lower()!=expected or r['committedThisPhase']!=rows-hits:
        raise ValueError(str((r['count'],r['diskHits'],r['solved'],hits,r['digest'],expected)))

def record(r,arm,condition,pages,order,rep):
    cols=r['runtime']['columns']
    active=r['runtime']['frames'][:r['activeFrames']]
    return dict(arm=arm,condition=condition,repeat=rep+1,order=order,pages=pages,
        first=r['firstReadyMs'],firstRedrawOpportunity=r['firstPresentOpportunityMs'],allReady=r['allReadyMs'],drained=r['drainedMs'],frameWork=r['raw']['ownerFrameWorkMs'][:len(active)],
        frameIntervals=r['raw']['frameIntervalMs'][:len(active)-1],frameColumns=cols,frames=active,backlog=r['raw']['backlog'],
        handoff={name:r['raw'][name] for name in ('readyIds','readyMs','readyFrames','installedIds','installedMs','durableIds','durableMs','stageMs')}
            if r.get('layerLifetime') is not None else None,
        selection=r.get('layerLifetime'),outerSelectionMs=r['raw']['stageMs'].get('selectOuterBasisOwner'),
        peakRSS=r['peakRssBytes'],commits=r['committedThisPhase'],hits=r['diskHits'],solved=r['solved'])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('core','caller','manifest','work','output'):p.add_argument('--'+name,type=Path,required=True)
    for name in ('port-core','port-caller'):p.add_argument('--'+name,type=Path)
    p.add_argument('--prepare-contours',type=int,help='Generate this many public solver inputs and exit before building the trial')
    p.add_argument('--opt-in',type=Path,help='Optionally compare the same consumer on a separately verified compact-index copy')
    p.add_argument('--background',type=Path,help='Stopped V2 mixed-history catalogue, copied into each V2 producer before seeding')
    p.add_argument('--dotnet',default='dotnet');p.add_argument('--repeats',type=int,default=3);p.add_argument('--build-only',action='store_true')
    p.add_argument('--layered',action='store_true',help='Include the live overlapping lower selector on each installed result and check its lifetime on game switch')
    p.add_argument('--reuse-build',action='store_true')
    a=p.parse_args();a.work=a.work.resolve();a.work.mkdir(parents=True,exist_ok=True)
    a.rows,a.vertices,a.period_ms,a.burst=96,256,8,4
    if a.prepare_contours:
        export_contours(a);return
    path=a.work/'binaries.json'
    if a.reuse_build:binaries=json.loads(path.read_text())
    else:
        marker=provider_ab.engine_marker(a.dotnet,a.work,int(subprocess.check_output([a.dotnet,'--version'],text=True).split('.')[0]))
        if not bool(a.port_core)==bool(a.port_caller):p.error("Supply both unoptimized port trees")
        binaries={arm:build(a,arm,marker) for arm in (('uat','port','candidate') if a.port_core else ('uat','candidate'))}
        path.write_text(json.dumps(binaries,indent=2))
    if a.opt_in:
        if not a.background:p.error('Provide the comparable base catalogue for the prefix study')
        binaries['prefix']=binaries['candidate']
    (a.work/'provenance.json').write_text(json.dumps(provenance(binaries,a.manifest),indent=2)+'\n')
    if a.layered:
        sources={arm:layer_lifetime.checksums(a.port_caller if arm=='port' else a.caller,BASE_CALLER if arm=='uat' else None)
                 for arm in binaries}
        (a.work/'production-sources.json').write_text(json.dumps(sources,indent=2)+'\n')
    if not a.build_only:measure(a,binaries)

if __name__=='__main__':main()
