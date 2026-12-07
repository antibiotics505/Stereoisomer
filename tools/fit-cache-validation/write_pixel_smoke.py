"""Exercise the live overlay in public managed hosts, without claiming a rendered screen."""
import argparse
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import presentation
from run import build
from write_pixel_overlay import TRACE, change, prepare
from write_pixel_audit import trace


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('caller','core','output'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet')
    a=p.parse_args()
    a.caller=a.caller.resolve();a.core=a.core.resolve()
    a.core_ref=a.caller_ref=None
    a.light_auto=True
    result={}
    with tempfile.TemporaryDirectory(prefix='write-visual-proof-') as temp:
        w=Path(temp)
        c,k=prepare(a.caller,a.core,w/'overlay')
        presentation.stage(w,a,'candidate')
        d=w/'candidate'
        name='static Outfit Get('
        change(d/'Decisions.cs',presentation.declaration((a.caller/'Source/Clothing59.cs').read_text(),name),
               presentation.declaration((c/'Clothing59.cs').read_text(),name))
        shutil.copy2(c/'PixelWitness.cs',d);shutil.copy2(k/'WritePixelTrace.cs',d)
        os.environ['FIT_PIXEL_WITNESS']=str(w/'view.tsv')
        os.environ['FIT_WRITE_WITNESS']=str(w/'view-write.tsv')
        major=int(subprocess.check_output([a.dotnet,'--version'],text=True).split('.')[0])
        scenarios=presentation.execute(d,a.dotnet,major)
        if any(r['Failures'] for r in scenarios.values()):raise RuntimeError('Visible outfit ownership changed')
        host=list(csv.DictReader((w/'view.tsv').open(),delimiter='\t'))
        if {r['writeRun'] for r in host}!={r['run'] for r in trace(w/'view-write.tsv')}:raise RuntimeError('Run token mismatch')
        result['managedPresentationScenarios']=len(scenarios)
        (w/'frames').mkdir()
        dll=build(a,w/'frames',frames=True)
        src=dll.parents[3]
        for overlay in [*k.glob('*.cs'),*c.glob('*.cs')]:
            if (src/overlay.name).exists() or overlay.name=='WritePixelTrace.cs':shutil.copy2(overlay,src)
        f=src/'FramePerf.cs'
        change(f,'void Draw(int id,bool redraw){','void Draw(int id,bool redraw){\nusing var draft='+TRACE+'.View(1+id);')
        change(f,'using(Observe("ownerPanelSubmit"))state=work.Submit(inputs[i],warm);',
               'using('+TRACE+'.View(i+1)){'+TRACE+'.Capture(inputs[i]);state=work.Submit(inputs[i],warm);}')
        cp=subprocess.run([a.dotnet,'build',src/'Runner.csproj','-c','Release','--no-restore','-v','quiet'],capture_output=True,text=True)
        if cp.returncode:raise RuntimeError(cp.stdout+cp.stderr)
        for route in ('sheet-contact','panel'):
            inst=w/route;inst.mkdir()
            logfile=w/(route+'.tsv')
            env=dict(os.environ,FIT_WRITE_WITNESS=str(logfile))
            proc=subprocess.run([a.dotnet,dll,route,inst,inst/'save','4','128','8','2'],
                                env=env,capture_output=True,text=True,timeout=60)
            if proc.returncode:raise RuntimeError(proc.stdout+proc.stderr)
            events=trace(logfile);ops={}
            for e in events:
                if e['op']:ops.setdefault(e['op'],[]).append(e)
            if len(ops)!=4:raise ValueError(f'{route}: incomplete write operations {len(ops)}')
            checked=[]
            for op,ev in ops.items():
                states={v['state']:v for v in ev}
                if set(states)!={'issue','admitted','worker','commitEnter','commitReturn','Saved'}:raise ValueError(states)
                if len({(v['draft'],v['address'],v['key'],v['epoch'],v['format']) for v in ev})!=1:raise ValueError('Lost publication origin')
                if states['issue']['thread']==states['worker']['thread'] or states['commitReturn']['qpc']>states['Saved']['qpc']:raise ValueError('Writer scope')
                checked.append(states)
            result[route]=checked
    a.output.write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':main()
