"""Measure inter-Fit bookkeeping, validation instrumentation and task-level I/O in the layered 96-fit empty-install driver."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from allocation_handoff import check
from frames import argv
from identity import compile_project

HERE=Path(__file__).resolve().parent


def subst(text, old, new):
    if text.count(old)!=1:
        raise ValueError("Expected exactly one generated source anchor: "+old)
    return text.replace(old,new)


def build(a):
    root=a.work/('controls-probed' if a.mode=='setup-controls' else 'probed')
    shutil.copytree(a.runner.parents[3],root,ignore=shutil.ignore_patterns('bin','obj'))
    shutil.copyfile(HERE/'TailSiteR10.cs',root/'TailSiteR10.cs')
    p=root/'FramePerf.cs'
    s=p.read_text()
    s=subst(s,'public readonly void Dispose()=>samples.Enqueue((name,key,start,Now()-start,Environment.CurrentManagedThreadId==owner));','''public readonly void Dispose(){
        var sample=(name,key,start,Now()-start,Environment.CurrentManagedThreadId==owner);
        if (!sample.Item5){samples.Enqueue(sample);return;}
        using var log=At(TailSite.TraceEnqueue);
        Controlled(TailSite.TraceEnqueue);samples.Enqueue(sample);
    }''')
    lo=s.index('static void SheetRun('); hi=s.index('static void SettleSheets(',lo)
    t=s[lo:hi]
    for old,new in [
        ('Begin(n);int next=0;', 'PrepareTail();Begin(n);int next=0;'),
        ('BeginRuntimeCounters(); double t=Now();', 'StartTailFrame();BeginRuntimeCounters(); double t=Now();'),
        ('Arrive(pending,ref next,n,t,period,burst);','using(At(TailSite.Arrival))Arrive(pending,ref next,n,t,period,burst);'),
        ('using(Observe("ownerSheetPump"))','using(At(TailSite.Pump))using(Observe("ownerSheetPump"))'),
        ('maxSheetWriteReplay=Math.Max','using(At(TailSite.ReplayCount))maxSheetWriteReplay=Math.Max'),
        ('foreach(int i in inFlight.ToArray())','using(At(TailSite.CallbackLoop))foreach(int i in inFlight.ToArray())'),
        ('for(int j=0;j<attempts;j++)Draw','using(At(TailSite.Admissions))for(int j=0;j<attempts;j++)Draw'),
        ('var receipt=receipts[id];','drawId=id;using var whole=At(TailSite.Draw);var receipt=receipts[id];'),
        ('if(!redraw)currentStore!.Remember(receipt.Slot.Outfit);','if(!redraw)using(At(TailSite.Remember)){Controlled(TailSite.Remember);currentStore!.Remember(receipt.Slot.Outfit);}'),
        ('using(Observe(redraw?', 'using(At(TailSite.Fit))using(Observe(redraw?'),
        ('if(r.CacheKey!=null)ids[r.CacheKey]=id;', 'using var state=At(TailSite.ReturnState);using(At(TailSite.RegisterKey))if(r.CacheKey!=null)ids[r.CacheKey]=id;'),
        ('using(Observe("selectOuterBasis"))LayerLifetime.Install(r.Part);','using(At(TailSite.InstallBasis))using(Observe("selectOuterBasis"))LayerLifetime.Install(r.Part);'),
        ('FinishFrame(t,pending.Count,inFlight.Count,period);','drawId=-1;StopTailFrame();FinishFrame(t,pending.Count,inFlight.Count,period);')
    ]:t=subst(t,old,new)
    s=s[:lo]+t+s[hi:]
    s=subst(s,'var stages=TraceReport();','var tailSite=TailResult();var stages=TraceReport();')
    s=subst(s,'runtime=RuntimeReport(),layerLifetime,','tailSite,runtime=RuntimeReport(),layerLifetime,')
    p.write_text(s)
    p=root/'FitStore.cs'
    s=p.read_text()
    s=subst(s,'if(!ValidOutfit(key))return;\n        lock(historyLock){','''using(global::FramePerf.At(global::FramePerf.TailSite.RememberValidation))if(!ValidOutfit(key))return;
        var wait=global::FramePerf.At(global::FramePerf.TailSite.HistoryMonitor);
        lock(historyLock){
            wait.Dispose();
            using var body=global::FramePerf.At(global::FramePerf.TailSite.HistoryBody);''')
    p.write_text(s)
    p=root/'FitSqlite.cs'
    s=p.read_text()
    s=subst(s,'internal FitSqlite(string path, bool create) {','internal FitSqlite(string path, bool create) {\n        using var clock=global::FramePerf.At(global::FramePerf.TailSite.SqlOpen);')
    s=subst(s,'internal bool Next() {','internal bool Next() {\n            using var clock=global::FramePerf.At(global::FramePerf.TailSite.SqlStep);')
    p.write_text(s)
    if a.mode=='setup-controls':
        # The fault must be inside the exact archived bracket. Instrument only this fault binary.
        p=root/'FramePerf.cs';s=p.read_text()
        s=subst(s,'Controlled(TailSite.TraceEnqueue);samples.Enqueue(sample);',
            'if(name=="ownerSheetFit"){tailFinishedFits++;Controlled(TailSite.TraceEnqueue);}samples.Enqueue(sample);')
        s=subst(s,'using(At(TailSite.Admissions))for(int j=0;j<attempts;j++)Draw',
            'tailAdmissions=attempts;using(At(TailSite.Admissions))for(int j=0;j<attempts;j++)Draw')
        p.write_text(s)
        p=root/'TailSiteR10.cs';s=p.read_text()
        s=subst(s,'static int drawId=-1;', 'static int drawId=-1,tailFinishedFits,tailAdmissions;')
        s=subst(s,'ReadTailOs(osBefore);\n        tailActive=true;',
            'ReadTailOs(osBefore);tailFinishedFits=0;tailAdmissions=0;\n        tailActive=true;')
        s=subst(s,'if(!tailActive||controlUsed||frame<3', 'if(tailAdmissions<2||tailFinishedFits!=1||!tailActive||controlUsed||frame<3')
        p.write_text(s)
    compile_project(a.dotnet,root/'Runner.csproj')


def checked_control(result, strict_bracket=True):
    t=result['tailSite']; mode=t['mode']
    if mode=='natural':
        if t['injectionFrame']!=-1:raise ValueError('Natural trace has injection')
        return
    f=t['injectionFrame']
    if f<3:raise ValueError('Missing injected site')
    start,end=result['runtime']['frames'][f][:2]
    fits=sorted((s,s+d) for name,owner,s,d in result['runtime']['spans']
                if owner and name=='ownerSheetFit' and start<=s and s+d<=end)
    if strict_bracket and not any(e<=t['injectionStart'] and t['injectionEnd']<=s for (_,e),(s,_) in zip(fits,fits[1:])):
        raise ValueError('Control fell outside adjacent live Fit returns')
    target='TraceEnqueue' if 'enqueue' in mode else 'Remember'
    events=[x for x in t['events'] if x[0]==f and t['sites'][int(x[2])]==target and
            x[3]<=t['injectionStart'] and x[4]>=t['injectionEnd']]
    if not events:raise ValueError('Lost injected site '+target)
    wall=t['injectionEnd']-t['injectionStart'];cpu=t['injectionCpu']
    if mode.startswith('cpu-') and not (cpu>=24 and any(e[5]>=24 for e in events)):raise ValueError('Missing CPU')
    if mode=='wait-remember' and (wall<32 or cpu>wall*.5 or t['os'][f][7]<1):raise ValueError('Missing blocked task')
    if mode=='write-remember' and (t['os'][f][2]<262144 or t['os'][f][4]<1):raise ValueError('Missing owner file writes')


@contextmanager
def pin_contenders(case):
    if case not in ('pinned-idle','pinned-pressure'):
        yield None
        return
    mask={min(os.sched_getaffinity(0))}
    def pin():
        os.sched_setaffinity(0,mask)
    competitors=[]
    try:
        # Keep the same process count and affinity in both arms. Contenders run only in the diagnostic.
        for _ in range(2):
            script="while True: pass" if case=='pinned-pressure' else "import time; time.sleep(90)"
            competitors.append(subprocess.Popen([sys.executable,'-c',script],preexec_fn=pin))
        yield pin
    finally:
        for child in competitors:child.terminate()
        for child in competitors:child.wait()


def run(a):
    expected=hashlib.sha256()
    witnesses=(a.runner.parents[3]/'witnesses.json').read_bytes()
    for row in json.loads(witnesses)[:96]:expected.update((a.manifest.parent/row['result']).read_bytes())
    expected=expected.hexdigest()
    probe_root=a.work/('controls-probed' if a.mode in ('controls','runnable') else 'probed')
    probe=probe_root/a.runner.relative_to(a.runner.parents[3])
    if a.prior_runner:
        if witnesses!=(a.prior_runner.parents[3]/'witnesses.json').read_bytes():raise ValueError('Different prior witness set')
    hashes={k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in {'plain':a.runner,'diagnostic':probe}.items()}
    if a.prior_runner:hashes['prior']=hashlib.sha256(a.prior_runner.read_bytes()).hexdigest()
    result=dict(digest=expected,binarySha256=hashes,sourceSha256={f.name:hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(probe_root.glob('*.cs'))},runs=[])
    normals=(['prior'] if a.prior_runner else [])+['plain','natural']
    controls=['cpu-enqueue','cpu-remember','wait-remember','write-remember','blind-enqueue']
    for rep in range(a.pairs if a.mode=='normal' else 1):
        for order in ('forward','reverse'):
            cases=normals if a.mode=='normal' else ['pinned-idle','pinned-pressure'] if a.mode=='runnable' else controls
            for case in cases if order=='forward' else reversed(cases):
                exe=a.prior_runner if case=='prior' else a.runner if case=='plain' else probe
                with tempfile.TemporaryDirectory(dir=a.work) as tmp:
                    install,save=(Path(tmp)/s for s in ('install','save'));install.mkdir();save.mkdir()
                    mode='cpu-remember' if a.mode=='runnable' else case
                    with pin_contenders(case) as pin:
                        proc=subprocess.run(argv(a,exe,'sheet-contact',(install,save)),env=dict(os.environ,FIT_FRAME_TRACE='1',
                            FIT_ALLOCATION_WITNESS='0',FIT_RECEIPT='public',TAIL_SITE_CONTROL=mode),preexec_fn=pin,
                            capture_output=True,text=True,timeout=120)
                    if proc.returncode:raise ValueError(proc.stdout[-500:]+proc.stderr)
                    r=json.loads(proc.stdout.splitlines()[-1]);check(r,0,expected,96)
                    if r['layerLifetime']['selections']!=96:raise ValueError('Installation did not exercise lower selection')
                    if case not in ('prior','plain'):
                        if len(r['tailSite']['os'])!=r['activeFrames']:raise ValueError('Missing per-task frame samples')
                        if case=='blind-enqueue':
                            try:checked_control(r,a.mode!='first-site-controls')
                            except ValueError as e:
                                if 'Lost injected site TraceEnqueue' not in str(e):raise
                                r['detectedBlindMutant']=str(e)
                            else:raise ValueError('Accepted erased timer')
                        else:checked_control(r,a.mode!='first-site-controls')
                        if case=='pinned-pressure':
                            t=r['tailSite']
                            if t['os'][t['injectionFrame']][0]<10_000_000:raise ValueError('Runnable control failed')
                    result['runs'].append(dict(case=case,rep=rep+1,order=order,metrics=r))
                    a.output.write_text(json.dumps(result,separators=(',',':')))
                    print(rep,order,case,len(r['runtime']['frames']),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('runner','manifest','work','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--prior-runner',type=Path);p.add_argument('--pairs',type=int,default=3)
    p.add_argument('--dotnet',default='dotnet');p.add_argument('--mode',choices=('setup','setup-controls','normal','controls','first-site-controls','runnable'),required=True)
    a=p.parse_args();a.runner=a.runner.resolve();a.work=a.work.resolve();a.work.mkdir(parents=True,exist_ok=True)
    if a.prior_runner:a.prior_runner=a.prior_runner.resolve()
    a.rows,a.vertices,a.period_ms,a.burst=96,256,8,4
    if a.mode.startswith('setup'):build(a)
    else:run(a)


if __name__=='__main__':main()
