"""Summarize fresh-process first_install trials and their observed worst-frame overlap."""
from collections import defaultdict
import argparse
import json
from pathlib import Path

from allocation_summary import q

def summarize(raw):
    groups=defaultdict(list)
    for run in raw['runs']:groups[run['case']].append(run)
    report={}
    for case,runs in groups.items():
        rows=[];work=[];interval=[];winner=None;peak=-1
        for run in runs:
            m=run['metrics'];active=m['runtime']['frames'][:m['activeFrames']]
            cols=m['runtime']['columns'];fs=[dict(zip(cols,line)) for line in active]
            work.extend(x['endMs']-x['startMs'] for x in fs);interval+=m['raw']['frameIntervalMs'][:len(active)-1]
            i=max(range(len(fs)),key=lambda j:fs[j]['endMs']-fs[j]['startMs']);worst=fs[i];tw=worst['endMs']-worst['startMs']
            if tw>peak:
                peak=tw;stage=defaultdict(float)
                for name,owner,start,dur in m['runtime']['spans']:
                    if owner:stage[name]+=max(0,min(worst['endMs'],start+dur)-max(worst['startMs'],start))
                winner=dict(order=run['order'],trial=run['rep'],frame=i,counters=worst,spans={k:v for k,v in stage.items() if v>0})
            c=m.get('firstInstall',{});fi=m['firstFrame'];pre=fs[:fi+1]
            item=dict(first=m['firstReadyMs'],firstPresent=m['firstPresentOpportunityMs'],allReady=m['allReadyMs'],drain=m['drainedMs'],
                ownerCpu=sum(f['ownerCpuMs'] for f in fs),ownerAllocated=sum(f['ownerAllocatedBytes'] for f in fs),firstFrameJit=fs[0]['ownerJitMs'],
                throughFirstFrameJit=sum(f['ownerJitMs'] for f in pre),throughFirstFrameGc=sum(f['processGcPauseMs'] for f in pre),
                throughFirstFrameOwnerCPU=sum(f['ownerCpuMs'] for f in pre),gcPauseMax=max(f['processGcPauseMs'] for f in fs),
                activePauses=sum(f['processGcPauseMs'] for f in fs),peakRss=m['peakRssBytes'],peakQueuedWrites=m['afterOfferQueue']['PeakCount'],
                maximumFrame=tw)
            if c:
                item.update(firstWriteStarts=c['firstWriteBeganMs'],firstWriteEnds=c['firstWriteEndedMs'],injectedWriterHold=c['heldWriterMs'],
                    firstWorkerPersist=c['firstWriteEndedMs']-c['firstWriteBeganMs']-c['heldWriterMs'],preparedMethods=c['precompiled'],
                    prepareMs=c['prepareMs'],prepareJit=c['prepareJit'],geometryInjected=c['addedGeometryMs'],forcedGc=c['forcedGcMs'])
            rows.append(item)
        report[case]=dict(runs=len(rows),owner=q(work),frameIntervals=q(interval),metrics={k:q(r[k] for r in rows) for k in rows[0]},
            worst=winner,perOrder={order:q(x['endMs']-x['startMs'] for r in runs if r['order']==order
                    for x in [dict(zip(r['metrics']['runtime']['columns'],v)) for v in r['metrics']['runtime']['frames'][:r['metrics']['activeFrames']]])
                    for order in ('forward','reverse')})
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();a.output.write_text(json.dumps(summarize(json.loads(a.input.read_text())),indent=2)+'\n')
