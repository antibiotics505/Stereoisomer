"""Summarize an allocation_handoff result; all elapsed/CPU/pause durations are ms."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

def q(data):
    v=sorted(data)
    return {n:round(v[math.ceil(len(v)*rank)-1],4) for n,rank in
            (('p50',.50),('p95',.95),('p99',.99),('max',1))} if v else None

def summarize(doc):
    batches=defaultdict(list)
    for row in doc['runs']:batches[row['condition']+'/'+row['arm']].append(row)
    table={}
    for label,group in batches.items():
        frames=[v for r in group for v in r['frameWork']]
        def trace(r,name):
            i=r['frameColumns'].index(name)
            return [x[i] for x in r['frames']]
        slow=max(group,key=lambda r:max(r['frameWork']))
        i=slow['frameWork'].index(max(slow['frameWork']))
        table[label]=dict(runs=len(group),owner=q(frames),intervals=q(v for r in group for v in r['frameIntervals']),
            order={o:q(v for r in group if r['order']==o for v in r['frameWork']) for o in ('AB','BA')},
            first=q(r['first'] for r in group),
            firstRedrawOpportunity=q(r['firstRedrawOpportunity'] for r in group if 'firstRedrawOpportunity' in r),
            firstByOrder={o:q(r['first'] for r in group if r['order']==o) for o in ('AB','BA')},
            intervalByOrder={o:q(v for r in group if r['order']==o for v in r['frameIntervals']) for o in ('AB','BA')},
            outerBasis=q(v for r in group for v in (r.get('outerSelectionMs') or [])),
            drain=q(r['drained'] for r in group),
            peakRSSMiB=round(max(r['peakRSS'] for r in group)/1048576,2),
            activeOwnerAllocatedPerRun=q(sum(trace(r,'ownerAllocatedBytes')) for r in group),
            activeOwnerCpuPerRun=q(sum(trace(r,'ownerCpuMs')) for r in group),
            gcPauseOverlapPerRun=q(sum(trace(r,'processGcPauseMs')) for r in group),
            peakWaiting=max(line[1] for r in group for line in r['backlog']),
            peakQueuedWrites=max(line[4] for r in group for line in r['backlog']),
            worst=dict(repeat=slow['repeat'],order=slow['order'],frame=i,columns=slow['frameColumns'],
                       counters=slow['frames'][i],filePages=slow['pages']))
    return dict(workloadSamples=table,allocationAblations=doc['diagnostic'],digest=doc['digest'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args()
    a.output.write_text(json.dumps(summarize(json.loads(a.input.read_text())),indent=2)+'\n')
