"""First empty installation controls on a layered 96-result runner; time each intervention in a fresh process."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import allocation_handoff
import foreground_tail
import frames
import identity
import provider_ab

HERE=Path(__file__).resolve().parent
CASES=('plain','instrumented','prepare-methods','no-collections','forced-gc','writer-control','geometry-control')

def build(a):
    d=a.work/'instrumented'
    shutil.copytree(a.runner.parents[3],d,ignore=shutil.ignore_patterns('bin','obj'))
    shutil.copy2(HERE/'FirstInstallProbe.cs',d)
    change=provider_ab.change
    file=d/'FramePerf.cs'
    change(file,'LayerLifetime.Enter();','BeforeFirstRun();LayerLifetime.Enter();')
    change(file,'start=Now();\n#if MAINTENANCE','StartFirstCounters();start=Now();\n#if MAINTENANCE')
    change(file,'var now=Now();EndRuntimeCounters','EndFirstFrame();var now=Now();EndRuntimeCounters')
    s=file.read_text();mark='BeginRuntimeCounters(); double t=Now();'
    i=s.index(mark,s.index('static void SheetRun('))+len(mark)
    file.write_text(s[:i]+'InFirstFrame(frame);'+s[i:])
    change(file,'var stages=TraceReport();','var firstInstall=FirstReport();var stages=TraceReport();')
    change(file,'runtime=RuntimeReport(),layerLifetime,','firstInstall,runtime=RuntimeReport(),layerLifetime,')
    change(d/'GameFixture.cs','using var diagProbe=global::FramePerf.Observe("partManagedCtor");',
        'using var diagProbe=global::FramePerf.Observe("partManagedCtor");global::FramePerf.BeforeGeom();')
    change(d/'FitStore.Writer.cs','outcome=job.Persist(scope.Token)?',
        'using var firstWriteTiming=global::FramePerf.BeginWrite();outcome=job.Persist(scope.Token)?')
    identity.compile_project(a.dotnet,d/'Runner.csproj')
    return d/a.runner.relative_to(a.runner.parents[3])

def run(a):
    probe=a.runner if a.normal_only else build(a) if not a.reuse else a.work/'instrumented'/a.runner.relative_to(a.runner.parents[3])
    if a.build_only:return
    docs=[];out=a.output
    for rep in range(a.repeats):
        arms=('plain',) if a.normal_only else CASES
        for order,cases in [('forward',arms),('reverse',reversed(arms))]:
            for case in cases:
                with tempfile.TemporaryDirectory(dir=a.work) as td:
                    t=Path(td);i=t/'install';s=t/'save';i.mkdir();s.mkdir()
                    exe=a.runner if case=='plain' else probe
                    cmd=frames.argv(a,exe,'sheet-contact',(i,s))
                    env=dict(os.environ,FIT_FRAME_TRACE='1',FIT_RECEIPT='public',FIT_ALLOCATION_WITNESS='0',FIT_FIRST_INSTALL=case)
                    proc=subprocess.run(cmd,capture_output=True,text=True,env=env,timeout=100)
                    if proc.returncode:raise ValueError(case+proc.stderr+proc.stdout[-1000:])
                    r=json.loads(proc.stdout.splitlines()[-1]);allocation_handoff.check(r,0,a.digest,a.rows)
                    c=r.get('firstInstall',{}); frameset=r['runtime']['frames'][:r['activeFrames']]
                    if case=='prepare-methods' and (c['precompiled']<10 or c['prepareJit']<=0):raise ValueError(c)
                    if case=='no-collections' and (not c['noGc'] or c['changes']!=0):raise ValueError(c)
                    if case=='forced-gc' and (frameset[0][9]<1 or c['forcedGcMs']<=0):raise ValueError(c)
                    if case=='writer-control' and (c['heldWriterMs']<75 or c['firstWriteEndedMs']<=r['firstPresentOpportunityMs']):raise ValueError(c)
                    if case=='geometry-control' and (c['addedGeometryMs']<29 or max(r['raw']['stageMs']['partManagedCtorOwner'])<29):raise ValueError(c)
                    docs.append(dict(case=case,order=order,rep=rep+1,metrics=r))
                    out.write_text(json.dumps(dict(runs=docs),separators=(',',':')))
    data=dict(runs=docs,runner=foreground_tail.hashfile(a.runner),probe=foreground_tail.hashfile(probe))
    out.write_text(json.dumps(data,separators=(',',':')))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('runner','work','output'):p.add_argument('--'+name,type=Path,required=True)
    verify=p.add_mutually_exclusive_group(required=True);verify.add_argument('--digest')
    verify.add_argument('--manifest',type=Path,help='Independent solver manifest with the public blobs for the 96 selected witnesses')
    p.add_argument('--normal-only',action='store_true')
    p.add_argument('--dotnet',default='dotnet');p.add_argument('--repeats',type=int,default=3)
    p.add_argument('--reuse',action='store_true');p.add_argument('--build-only',action='store_true')
    a=p.parse_args();a.rows,a.vertices,a.period_ms,a.burst=96,256,8,4;a.runner=a.runner.resolve();a.work=a.work.resolve()
    if a.manifest:
        digest=hashlib.sha256()
        for w in json.loads((a.runner.parents[3]/'witnesses.json').read_text())[:a.rows]:
            digest.update((a.manifest.parent/w['result']).read_bytes())
        a.digest=digest.hexdigest()
    a.work.mkdir(parents=True,exist_ok=True);run(a)

if __name__=='__main__':main()
