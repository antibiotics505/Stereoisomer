"""Build a QA-only copy of the two caller files that record real outfit requests/publications."""
import argparse
import csv
import json
import os
import tempfile
from types import SimpleNamespace
from pathlib import Path
import shutil

def change(path,old,new):
    text=path.read_text()
    if text.count(old)!=1:raise ValueError('Published source no longer matches the witness hook')
    path.write_text(text.replace(old,new))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--caller',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--smoke',type=Path);parser.add_argument('--core',type=Path);parser.add_argument('--dotnet',default='dotnet')
    a=parser.parse_args()
    a.out.mkdir(parents=True)
    p=a.out/'Clothing59.cs';shutil.copy2(a.caller/'Source'/p.name,p)
    shutil.copy2(Path(__file__).with_name('PixelWitness.cs'),a.out)
    change(p,' static Outfit Get(Pawn p){',' static Outfit Get(Pawn p){\n  if(PixelWitness.Enabled)PixelWitness.Observe(p.thingIDNumber);')
    trigger='   BuildAppearance(p,draft,selection,shape,body);'
    change(p,trigger,'''   long pixelDraft=PixelWitness.Enabled?PixelWitness.Request(Current.Game,p.thingIDNumber,
    AutomaticClothingFit59.PresentationEpoch,SharedApparel.WearRevision(p),p.apparel.WornApparel.Select(x=>x.thingIDNumber).ToArray()):0;
'''+trigger)
    resolve='   owner.Resolve(draft,!draft.WaitingForFit,hold,first,ReleaseOutfit);'
    change(p,resolve,resolve+'''
   if(pixelDraft!=0&&!draft.WaitingForFit&&ReferenceEquals(owner.Displayed,draft))
    PixelWitness.Ready(pixelDraft,Current.Game,p.thingIDNumber,AutomaticClothingFit59.PresentationEpoch,
     SharedApparel.WearRevision(p),p.apparel.WornApparel.Select(x=>x.thingIDNumber).ToArray());''')

    if a.smoke:
        import presentation
        if not a.core:parser.error('--smoke needs --core')
        with tempfile.TemporaryDirectory() as td:
            t=Path(td);opt=SimpleNamespace(core=a.core,caller=a.caller,dotnet=a.dotnet,core_ref=None,caller_ref=None)
            presentation.stage(t,opt,'candidate')
            d=t/'candidate';proj=d/'Decisions.cs'
            origin=(a.caller/'Source/Clothing59.cs').read_text();after=p.read_text()
            change(proj,presentation.declaration(origin,'static Outfit Get('),presentation.declaration(after,'static Outfit Get('))
            shutil.copy2(a.out/'PixelWitness.cs',d)
            log=t/'witness.tsv';env=os.environ.get('FIT_PIXEL_WITNESS')
            try:
                os.environ['FIT_PIXEL_WITNESS']=str(log)
                major=int(presentation.cmd(a.dotnet,'--version').split('.')[0])
                cases=presentation.execute(d,a.dotnet,major)
            finally:
                if env is None:os.environ.pop('FIT_PIXEL_WITNESS',None)
                else:os.environ['FIT_PIXEL_WITNESS']=env
            if any(r['Failures'] for r in cases.values()):raise ValueError('Overlay changed tested presentation outcomes')
            with log.open() as file:events=list(csv.DictReader(file,delimiter='\t'))
            if not {'request','ready','watermark'}.issubset({e['state'] for e in events}):raise ValueError('Missing event class')
            requests={r['draft']:r for r in events if r['state']=='request'}
            for r in events:
                if r['state']!='ready':continue
                start=requests[r['draft']]
                if not all(r[k]==start[k] for k in ('pid','session','actor','epoch','wear','items')) or int(r['qpc'])<int(start['qpc']):
                    raise ValueError('Publication identity changed during request')
            a.smoke.write_text(json.dumps(dict(managed=True,scenarios=list(cases),events=events),indent=2)+'\n')

if __name__=='__main__':main()
