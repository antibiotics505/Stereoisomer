"""Find the largest same-frame inter-Fit gaps and join nested site, OS and runtime counters without adding overlapping spans."""
import argparse
from collections import defaultdict, Counter
import json
import math
from pathlib import Path


def q(values):
    s=sorted(values)
    return {k:round(s[math.ceil(p*len(s))-1],4) for k,p in [('p50',.5),('p95',.95),('p99',.99),('max',1)]} if s else {}


def elapsed_union(spans):
    done=-float('inf');total=0
    for a,b in sorted(spans):
        total+=max(0,b-max(a,done));done=max(b,done)
    return total


def partition(a,b,events):
    clipped=[(max(a,s),min(b,e),name,e-s,cpu) for name,s,e,cpu in events if s<b and e>a]
    bounds=sorted({a,b,*(v for row in clipped for v in row[:2])})
    parts=Counter()
    for s,e in zip(bounds,bounds[1:]):
        live=[row for row in clipped if row[0]<=s and row[1]>=e]
        name=min(live,key=lambda row:row[3])[2] if live else 'outsideSites'
        parts[name]+=e-s
    return {k:round(v,6) for k,v in parts.most_common() if v>.00001}


def values(run):
    r=run['metrics'];t=r.get('tailSite');rt=r['runtime']
    samples=rt['frames'][:r['activeFrames']]
    tagged=defaultdict(list)
    if t:
        for f,_,s,b,e,cpu in t['events']:tagged[int(f)].append((t['sites'][int(s)],b,e,cpu))
    owner=sorted((s,s+d,name) for name,main,s,d in rt['spans'] if main)
    fits=[(s,e) for s,e,name in owner if name=='ownerSheetFit']
    detail=[];gaps=[];stage_times=defaultdict(list);frame_times=[]
    for i,v in enumerate(samples):
        f=dict(zip(rt['columns'],v));a,b=f['startMs'],f['endMs'];tot=b-a
        frame_times.append(tot);ev=tagged[i];os=dict(zip(t['osColumns'],t['os'][i])) if t else {}
        item=dict(frame=i,wall=tot,ownerCPU=f['ownerCpuMs'],ownerJit=f['ownerJitMs'],procGc=f['processGcPauseMs'],
                 allocated=f['ownerAllocatedBytes'],gen2=f['gen2'],os=os)
        relevant=[(max(a,s),min(b,e)) for s,e,n in owner if s<b and e>a]
        item['oldUncovered']=max(0,tot-elapsed_union(relevant))
        if t:item['siteMs']=partition(a,b,ev)
        detail.append(item)
        for name,s,e,cpu in ev:stage_times[name].append((e-s,cpu))
        adjacent=[se for se in fits if a<=se[0] and se[1]<=b]
        for (_,lo),(hi,_) in zip(adjacent,adjacent[1:]):
            if hi<=lo:continue
            within=[(max(lo,s),min(hi,e)) for s,e,n in owner if s<hi and e>lo]
            gap=dict(frame=i,start=lo,end=hi,duration=hi-lo,oldUncovered=max(0,hi-lo-elapsed_union(within)),
                     frameCPU=f['ownerCpuMs'],frameWall=tot,frameGc=f['processGcPauseMs'],frameJit=f['ownerJitMs'],os=os)
            if t:
                gap['siteMs']=partition(lo,hi,ev)
                gap['longestSites']=[dict(site=name,start=s,end=e,wall=e-s,cpu=cpu)
                    for name,s,e,cpu in sorted((row for row in ev if row[1]>=lo-.005 and row[2]<=hi+.005),
                                                key=lambda row:row[2]-row[1],reverse=True)[:4]]
            gaps.append(gap)
    return dict(case=run['case'],rep=run['rep'],order=run['order'],owner=frame_times,first=r['firstReadyMs'],present=r['firstPresentOpportunityMs'],
                rss=r['peakRssBytes'],allReady=r['allReadyMs'],intervals=r['raw']['frameIntervalMs'][:r['activeFrames']-1],
                worst=max(detail,key=lambda x:x['wall']),largestGap=max(gaps,key=lambda x:x['oldUncovered'],default=None),
                gapSamples=[x['oldUncovered'] for x in gaps],stages=stage_times,frames=detail)


def result(raw):
    allrows=[values(run) for run in raw['runs']]
    out={}
    for case in dict.fromkeys(r['case'] for r in allrows):
        g=[r for r in allrows if r['case']==case]
        fields={}
        for k in ('owner','intervals','gapSamples'):fields[k]=q(x for r in g for x in r[k])
        for k in ('first','present','rss','allReady'):fields[k]=q(r[k] for r in g)
        fields['orders']={o:q(x for r in g if r['order']==o for x in r['owner']) for o in ('forward','reverse')}
        if case in ('prior','plain','natural'):
            others=('prior','plain') if case!='natural' else ('plain','natural')
            matched=[];n=0
            for r in g:
                peers=[row for row in allrows if (row['rep'],row['order'])==(r['rep'],r['order']) and row['case'] in others]
                count=min([len(r['owner']),*[len(row['owner']) for row in peers]])
                matched.extend(r['owner'][:count]);n+=count
            fields['sameOrdinalOwner']=dict(arms=others,frames=n,**q(matched))
        fields['worstPerRun']=[dict(rep=r['rep'],order=r['order'],**r['worst']) for r in g]
        fields['gapsPerRun']=[dict(rep=r['rep'],order=r['order'],**r['largestGap']) for r in g if r['largestGap']]
        fields['stages']={k:dict(count=len(pairs),wall=q(v for v,c in pairs),cpu=q(c for v,c in pairs))
             for k in dict.fromkeys(k for r in g for k in r['stages'])
             for pairs in [[datum for r in g for datum in r['stages'].get(k,[])]]}
        fields['evidence']=[dict(rep=r['rep'],order=r['order'],activeFrames=len(r['owner']),
                                 ownerIoReads=sum(x['os'].get('read_bytes',0) for x in r['frames']),
                                 ownerIoWrites=sum(x['os'].get('write_bytes',0) for x in r['frames']),
                                 runqueueMs=q(x['os']['runqueueNs']/1e6 for x in r['frames'] if x['os']))
                                 for r in g if r['stages']]
        faults=[]
        for run in raw['runs']:
            if run['case']!=case:continue
            m=run['metrics'];t=m.get('tailSite')
            if not t or t['injectionFrame']<0:continue
            i=t['injectionFrame'];start,end=t['injectionStart'],t['injectionEnd']
            f=m['runtime']['frames'][i]
            fits=sorted((s,s+d) for n,owner,s,d in m['runtime']['spans'] if owner and n=='ownerSheetFit' and f[0]<=s and s+d<=f[1])
            gap=next((s-e for (_,e),(s,_) in zip(fits,fits[1:]) if e<=start<=end<=s),None)
            faults.append(dict(order=run['order'],frame=i,injectionMs=end-start,injectionCPU=t['injectionCpu'],
                legacyGapMs=gap,frameCPU=f[2],frameGc=f[6],frameJit=f[3],os=dict(zip(t['osColumns'],t['os'][i])),
                rejectedMutant=m.get('detectedBlindMutant')))
        if faults:fields['faults']=faults
        out[case]=fields
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('raw',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();a.out.write_text(json.dumps(result(json.loads(a.raw.read_text())),indent=2)+'\n')


if __name__=='__main__':main()
