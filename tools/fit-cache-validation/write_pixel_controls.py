"""Falsify write-to-desktop correlation with generated traces and frames. No game observations."""
import argparse
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from first_pixel import Capture, audit
from write_pixel_audit import correlate

RUN = '8f' * 16
HOST = 'state seq pid qpc frequency draft session actor epoch wear items writeRun'.split()
WRITE = 'run pid frequency seq qpc thread state op draft address key epoch format'.split()


def tsv(path, fields, rows):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter='\t')
        writer.writeheader()
        for i, row in enumerate(rows):
            writer.writerow(dict(row, seq=i+1))


def control(folder, case):
    colors = {'old': (40,80,100), 'target': (180,190,167), 'native': (220,50,90), 'wrong': (28,51,172)}
    for label, color in colors.items():
        Image.new('RGB',(2,2),color).save(folder/(label+'.png'))
    Image.new('RGB',(2,2),'white').save(folder/'mask.png')
    sequence = ['old','native' if case=='2D-flash' else 'old','target','target']
    frames = [np.full((2,2,4), (*reversed(colors[k]),255), dtype=np.uint8) for k in sequence]
    np.stack(frames).tofile(folder/'pixels.bgra')
    (folder/'capture.json').write_text(json.dumps(dict(width=2,height=2,gamePid=42,frequency=1000)))
    (folder/'complete').write_text('4')
    (folder/'frames.csv').write_text('frame,presentQpc,accumulated,protected,unobscured\n'+
        ''.join(f'{i},{q},{2 if i==1 and case=="missed-frame" else 1},0,1\n' for i,q in enumerate([100,120,150,160])))
    def host(state, q, draft):
        return dict(state=state, pid=42, qpc=q, frequency=1000, draft=draft, session=1,
                    actor=4, epoch=2, wear=8, items='17',writeRun=RUN)
    hosts=[host('request',105,7),host('request',125,8),host('ready',130,8),host('watermark',240,0)]
    if case=='stale-gear':hosts[2]['wear']=7
    if case=='cross-save':hosts[0]['session']=2
    if case=='other-pawn':hosts[0]['actor']=3
    if case=='missing-publication':hosts.pop(2)
    tsv(folder/'hosts.tsv',HOST,hosts)
    issue=155 if case=='visible-before-write' else 112
    commit=115 if case=='commit-before-pixel' else 171
    def event(state, q, draft=7, op=1, thread=1):
        return dict(run=RUN,pid=42,frequency=1000,qpc=q,thread=thread,state=state,op=op,
                    draft=draft,address='s'+'B'*64,key='A'*64,epoch=11,format=5)
    events=[event('dependency',109,op=0),event('dependency',127,8,0),event('issue',issue),
            event('admitted',issue+1),event('worker',issue+2,thread=9),
            event('commitEnter',commit-1,thread=9),event('commitReturn',commit,thread=9),
            event('Saved',commit+1,thread=9),event('watermark',250,0,0)]
    if case in ('busy-retry','missing-failed-return'):
        retry=[event('commitEnter',117,thread=9),event('commitFailed',119,thread=9),event('worker',126,thread=9)]
        if case=='missing-failed-return':retry.pop(1)
        events[5:5]=retry
    if case=='wrong-final-key':events[1]['key']='C'*64
    if case=='wrong-final-address':events[1]['address']='s'+'D'*64
    if case=='wrong-epoch':events[6]['epoch']=12
    if case=='other-run':events[6]['run']='0f'*16
    if case=='other-pid':events[6]['pid']=43
    if case=='worker-on-owner':
        for e in events:e['thread']=1
    if case=='missing-commit':events.pop(6)
    if case=='cancelled':events[7]['state']='Cancelled'
    if case=='missing-watermark':events.pop()
    if case=='two-eligible-writes':
        events.extend(dict(e,op=2) for e in events.copy() if e['op'])
    tsv(folder/'writes.tsv',WRITE,events)
    spec=dict(mask='mask.png',witness='hosts.tsv',writes='writes.tsv',
              references={name:name+'.png' for name in colors},
              phases=[dict(name=case,request=7,actor=4,expectedItems=[17],endFrame=3,
                           allowedBefore=['old'],target='target')])
    cap=Capture(folder)
    return correlate(cap,spec,folder,audit(cap,spec,folder))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    cases={'commit-before-pixel':38,'pixel-before-commit':38,'visible-before-write':-5,'busy-retry':38}
    negatives=['2D-flash','missed-frame','stale-gear','cross-save','other-pawn','missing-publication',
               'wrong-final-key','wrong-final-address','wrong-epoch','other-run','other-pid','worker-on-owner',
               'missing-commit','missing-failed-return','cancelled','missing-watermark','two-eligible-writes']
    results={}
    with TemporaryDirectory() as f:
        for name in [*cases,*negatives]:
            try:
                report=control(Path(f),name)
            except ValueError as e:
                if name in cases:raise
                results[name]={'rejected':str(e)}
            else:
                if name not in cases or report['phases'][0]['issueToFirstTargetPixelMs']!=cases[name]:
                    raise RuntimeError('Control failed: '+name)
                results[name]=report
    args.output.write_text(json.dumps(dict(generatedControls=results),indent=2)+'\n')

if __name__=='__main__':
    main()
