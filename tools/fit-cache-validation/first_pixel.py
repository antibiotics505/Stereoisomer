"""Audit actual compositor pixels in a fixed pawn ROI; unknown, protected and missed frames fail closed."""
import argparse
import csv
import json
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image


class Capture:
    def __init__(self,folder):
        metadata=json.loads((folder/'capture.json').read_text())
        self.frequency=int(metadata['frequency']);self.pid=int(metadata['gamePid'])
        width,height=int(metadata['width']),int(metadata['height'])
        with (folder/'frames.csv').open(newline='') as file:
            self.rows=[{k:int(v) for k,v in r.items()} for r in csv.DictReader(file)]
        n=len(self.rows)
        if min(width,height,self.frequency,n)<1 or int((folder/'complete').read_text())!=n:
            raise ValueError('Incomplete capture')
        if (folder/'pixels.bgra').stat().st_size!=4*width*height*n:raise ValueError('Truncated pixel stream')
        if any(r['frame']!=i or r['presentQpc']<=0 or i and r['presentQpc']<=self.rows[i-1]['presentQpc'] for i,r in enumerate(self.rows)):
            raise ValueError('Invalid frame sequence or compositor clock')
        self.pixels=np.memmap(folder/'pixels.bgra',dtype='uint8',mode='r',shape=(n,height,width,4))

    def rgb(self,index):
        return self.pixels[index,:,:,2::-1]


def rgb(path):
    with Image.open(path) as image:return np.array(image.convert('RGB'),dtype=np.int16)


def read_witness(folder,c,spec):
    with (folder/spec['witness']).open(newline='',encoding='utf-8-sig') as file:
        result=[]
        for line in csv.DictReader(file,delimiter='\t'):
            row={k:int(line[k]) for k in ('seq','pid','qpc','frequency','draft','session','actor','epoch','wear')}
            row['state']=line['state'];row['items']=[int(v) for v in line['items'].split(',') if v]
            if row['frequency']!=c.frequency or row['pid']!=c.pid or row['state'] not in ('request','ready','watermark'):
                raise ValueError('Invalid witness clock or event')
            result.append(row)
    if sorted(r['seq'] for r in result)!=list(range(1,len(result)+1)):raise ValueError('Missing witness events')
    return result

def identity(row):
    return tuple(row[k] for k in ('session','actor','epoch','wear','items'))

def audit(c,spec,folder,pixels_only=False):
    witnesses=[] if pixels_only else read_witness(folder,c,spec)
    tol=int(spec.get('channelTolerance',0))
    if not 0<=tol<=127:raise ValueError('Invalid tolerance')
    mask=np.any(rgb(folder/spec['mask'])!=0,axis=2)
    refs={name:[rgb(folder/file) for file in (files if isinstance(files,list) else [files])]
          for name,files in spec['references'].items()}
    shape=c.pixels.shape[1:3]
    if mask.shape!=shape or not mask.any() or any(not images or any(r.shape[:2]!=shape for r in images) for images in refs.values()):
        raise ValueError('Mask and references must match the ROI')
    refs={k:np.stack([v[mask] for v in images]) for k,images in refs.items()}
    reports=[]
    for phase in spec['phases']:
        target=phase['target'];before=set(phase['allowedBefore'])
        accepted=None;hostFailures=[]
        if pixels_only:event=int(phase['eventQpc'])
        else:
            def requested(draft):
                match=[r for r in witnesses if r['state']=='request' and r['draft']==draft]
                if len(match)!=1:raise ValueError('Missing or duplicate actual request')
                return match[0]
            begin=requested(phase['request']);wanted=requested(phase.get('targetRequest',phase['request']))
            if begin['qpc']>wanted['qpc'] or wanted['actor']!=phase['actor'] or wanted['items']!=phase['expectedItems']:
                raise ValueError('Request does not identify the expected pawn and worn item instances')
            event=begin['qpc']
            drafts={r['draft']:r for r in witnesses if r['state']=='request'}
            eligible=[r for r in witnesses if r['state']=='ready' and identity(r)==identity(wanted) and
                      r['draft']>=wanted['draft'] and r['qpc']>=wanted['qpc'] and r['draft'] in drafts and identity(r)==identity(drafts[r['draft']]) and r['qpc']>=drafts[r['draft']]['qpc']]
            if eligible:accepted=min(r['qpc'] for r in eligible)
            else:hostFailures.append([None,'no matching new host publication'])
        end=int(phase['endFrame'])
        start=next((i for i,r in enumerate(c.rows) if r['presentQpc']>=event),None)
        if start is None or start==0 or not start<=end<len(c.rows) or target in before or not before:
            raise ValueError('An event needs an observed prior frame and a target distinct from allowed waiting states')
        if target not in refs or not before.issubset(refs):raise ValueError('Missing reference')
        alternatives=[img for name,images in refs.items() if name!=target for img in images]
        exclusive=np.stack([np.logical_and.reduce([np.any(np.abs(img-other)>2*tol,axis=1) for other in alternatives])
                            for img in refs[target]])
        if not np.any(exclusive):raise ValueError('No target-specific pixel separates the references')
        rows=[];failures=list(hostFailures);first_pixel=None;first_full=None
        if not pixels_only:
            if not any(r['state']=='watermark' and r['qpc']>c.rows[end]['presentQpc'] for r in witnesses):
                failures.append([end,'host witness has not flushed through the last audited frame'])
            for r in witnesses:
                if (r['state']=='ready' and wanted['qpc']<=r['qpc']<=c.rows[end]['presentQpc'] and
                    r['actor']==wanted['actor'] and identity(r)!=identity(wanted)):
                    failures.append([None,'wrong subsequent publication for this pawn'])
        for i in range(start-1,end+1):
            frame=c.rows[i];pix=c.rgb(i)[mask].astype(np.int16)
            same={name:np.all(np.abs(pix-r)<=tol,axis=2) for name,r in refs.items()}
            exact=[n for n,m in same.items() if np.any(np.all(m,axis=1))];state=exact[0] if len(exact)==1 else 'UNKNOWN'
            if frame['protected'] or frame['accumulated']!=1 or frame.get('unobscured')!=1:failures.append([i,'protected, occluded or missing compositor update'])
            if i<start:
                if state not in before:failures.append([i,'unexpected pre-event pixels: '+state])
            else:
                if first_pixel is None and np.any(same[target]&exclusive):first_pixel=i
                if state==target and first_full is None:first_full=i
                if state not in ({target} if first_full is not None else before|{target}):
                    failures.append([i,'illegal transition: '+state])
            rows.append(dict(frame=i,qpc=frame['presentQpc'],state=state,targetPixels=int(np.any(same[target]&exclusive,axis=0).sum())))
        if accepted is not None and first_pixel is not None and c.rows[first_pixel]['presentQpc']<accepted:
            failures.append([first_pixel,'target pixels preceded its new publication'])
        if first_full is None:failures.append([end,'complete target absent'])
        def event_time(i):return (c.rows[i]['presentQpc']-event)*1000/c.frequency if i is not None else None
        reports.append(dict(name=phase['name'],passed=not failures,failures=failures,frames=rows,
            firstTargetPixelFrame=first_pixel,firstTargetPixelMs=event_time(first_pixel),
            firstCompleteFrame=first_full,firstCompleteMs=event_time(first_full),eventQpc=event,publicationQpc=accepted))
    if not reports:raise ValueError('At least one transition is required')
    return dict(passed=all(r['passed'] for r in reports) if not pixels_only else None,visualPassed=all(r['passed'] for r in reports),verifiedPublication=not pixels_only,phases=reports)


def self_test():
    with tempfile.TemporaryDirectory() as temp:
        d=Path(temp); colors={'old3d':(40,80,100),'target3d':(180,190,167),'native':(220,50,90),'late':(28,51,172)}
        images={}
        for k,color in colors.items():
            a=np.zeros((6,8,3),dtype='uint8');a[1:5,2:6,:]=color;images[k]=a
            Image.fromarray(a).save(d/(k+'.png'))
        mask=np.zeros((6,8,3),dtype='uint8');mask[1:5,2:6,:]=255;Image.fromarray(mask).save(d/'mask.png')
        def evaluate(sequence,before='old3d',dropped=False,protected=False,occluded=False,stale=False,premature=False):
            arr=[]
            for name in sequence:
                f=images[name].copy() if name!='mixed' else images['old3d'].copy()
                if name=='mixed':f[1,2]=colors['target3d']
                arr.append(np.concatenate([f[:,:,::-1],np.full((6,8,1),255,dtype='uint8')],axis=2))
            np.stack(arr).tofile(d/'pixels.bgra')
            (d/'capture.json').write_text(json.dumps(dict(width=8,height=6,frequency=1000,gamePid=42)))
            (d/'complete').write_text(str(len(arr)))
            (d/'frames.csv').write_text('frame,presentQpc,receivedQpc,accumulated,protected,unobscured\n'+''.join(
                f'{i},{100+i*10},{101+i*10},{2 if dropped and i==2 else 1},{1 if protected and i==2 else 0},{0 if occluded and i==2 else 1}\n' for i in range(len(arr))))
            (d/'witness.tsv').write_text('state\tseq\tpid\tqpc\tfrequency\tdraft\tsession\tactor\tepoch\twear\titems\n'+
                'request\t1\t42\t105\t1000\t7\t1\t4\t2\t8\t17\n'+
                ('ready\t2\t42\t103\t1000\t6\t1\t4\t2\t7\t17\n' if stale else f'ready\t2\t42\t{139 if premature else 109}\t1000\t7\t1\t4\t2\t8\t17\n')+'watermark\t3\t42\t999\t1000\t0\t0\t4\t0\t0\t\n')
            spec=dict(witness='witness.tsv',mask='mask.png',references={k:k+'.png' for k in colors},phases=[dict(name='transition',eventQpc=105,request=7,actor=4,expectedItems=[17],endFrame=len(arr)-1,
                allowedBefore=[before],target='target3d')])
            return audit(Capture(d),spec,d)
        cases={}
        for name,seq,pre,drop,protect,ok in [
            ('retained',['old3d','old3d','target3d'],'old3d',False,False,True),
            ('absent-first',['native','native','target3d'],'native',False,False,True),
            ('2D-flash',['old3d','native','target3d'],'old3d',False,False,False),
            ('late-after-target',['old3d','target3d','late'],'old3d',False,False,False),
            ('partial-target',['old3d','mixed','target3d'],'old3d',False,False,False),
            ('dropped',['old3d','old3d','target3d'],'old3d',True,False,False),
            ('protected',['old3d','old3d','target3d'],'old3d',False,True,False),
            ('occluded',['old3d','old3d','target3d'],'old3d',False,False,False),
            ('stale-publication',['old3d','old3d','target3d'],'old3d',False,False,False),
            ('premature-pixels',['old3d','old3d','target3d'],'old3d',False,False,False),
            ('never-completed',['old3d','old3d','old3d'],'old3d',False,False,False)]:
            report=evaluate(seq,pre,drop,protect,name=='occluded',name=='stale-publication',name=='premature-pixels');cases[name]=report
            if report['passed']!=ok:raise ValueError(name)
        if cases['partial-target']['phases'][0]['firstTargetPixelMs']!=5 or cases['partial-target']['phases'][0]['firstCompleteMs']!=15:
            raise ValueError('Partial first target pixels were conflated with complete presentation')
        return cases

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture',type=Path);parser.add_argument('--spec',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--pixels-only',action='store_true');parser.add_argument('--full-mask',action='store_true');parser.add_argument('--extract',type=int);parser.add_argument('--self-test',action='store_true')
    a=parser.parse_args()
    if a.self_test:report=self_test()
    else:
        if not a.capture:parser.error('Supply --capture')
        capture=Capture(a.capture)
        if a.full_mask:
            Image.fromarray(np.full(capture.pixels.shape[1:3],255,dtype='uint8')).save(a.output);return
        if a.extract is not None:
            if not 0<=a.extract<len(capture.rows):raise ValueError('Invalid frame index')
            Image.fromarray(capture.rgb(a.extract)).save(a.output);return
        if not a.spec:parser.error('Supply --spec')
        report=audit(capture,json.loads(a.spec.read_text()),a.spec.parent,a.pixels_only)
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    if report.get('passed') is False or report.get('visualPassed') is False:raise SystemExit(1)

if __name__=='__main__':main()
