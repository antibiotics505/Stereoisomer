"""Summarize normal cold/current-process warm points separately from the attributable diagnostic observations."""
import argparse
import json
import math
import statistics
from pathlib import Path


def quantiles(values):
    x=sorted(values)
    return {label:round(x[math.ceil(q*len(x))-1],4) for label,q in (('p50',.50),('p95',.95),('p99',.99),('max',1))}


def population(runs,phase):
    def times(r):
        return [v*1000/r[phase]['tickFrequency'] for v in r[phase]['ticks']]
    values=[times(r) for r in runs]
    individual=[quantiles(seq) for seq in values]
    def pick(skip):
        choices=[]
        for row,seq in zip(runs,values):
            i=max(range(skip,len(seq)),key=seq.__getitem__)
            v=dict(index=i,ms=seq[i],trial=row['trial'],order=row['order'],arm=row['arm'])
            if row[phase]['slow']:
                m=next(w for w in row[phase]['slow'] if w['index']==i)
                v.update(m)
            choices.append(v)
        return max(choices,key=lambda v:v['ms'])
    return dict(processes=len(runs),n=sum(map(len,values)),pooled=quantiles(v for seq in values for v in seq),
        medianProcessQuantile={k:statistics.median(c[k] for c in individual) for k in individual[0]},
        byOrder={o:quantiles(v for r,seq in zip(runs,values) if r['order']==o for v in seq) for o in ('AB','BA')},
        first=quantiles(seq[0] for seq in values),globalWorst=pick(0),worstAfterFirst=pick(1),
        occFirst=sum(seq.index(max(seq))==0 for seq in values),cpuMs=quantiles(r[phase]['processCpuMs'] for r in runs),
        allocated=quantiles(r[phase]['allocated'] for r in runs),peakRssMiB=max(r[phase]['peakRss'] for r in runs)/2**20)


def check_controls(source):
    for r in source['runs']:
        event=next(w for w in r['first']['slow'] if w['index']==31)
        observed=event['pieces']['sqliteStep']
        if r['control']=='sleep' and observed['wallMs']-observed['cpuMs']<35:
            raise ValueError('The deliberately parked thread was absent from its sqlite step interval')
        if r['control']=='collect' and observed['gen2']<1:
            raise ValueError('The forced generation-two collection was absent from its sqlite step interval')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    controls=json.loads((a.work/'control.json').read_text())
    check_controls(controls)
    broken=json.loads(json.dumps(controls))
    for r in broken['runs']:
        for v in r['first']['slow']:
            if v['index']==31:
                v['pieces']['sqliteStep']=v['pieces']['return']
    try:check_controls(broken)
    except ValueError:pass
    else:raise AssertionError('A measurement assigned to a different segment escaped the control')
    out=dict(shiftedControlRejected=True)
    for file in ('normal','primed','diagnostic','native'):
        d=json.loads((a.work/(file+'.json')).read_text())
        out[file]={}
        for arm in ('v4','v5'):
            rs=[r for r in d['runs'] if r['arm']==arm]
            if any(r['residentBefore']['resident'] for r in rs):raise ValueError('Nonempty Linux page cache')
            out[file][arm]={phase:population(rs,phase) for phase in ('first','warm')}
    watches=set()
    for arm,d in out['normal'].items():watches.add(d['first']['worstAfterFirst']['index'])
    for arm,d in out['diagnostic'].items():watches.add(d['first']['worstAfterFirst']['index'])
    normal=json.loads((a.work/'normal.json').read_text())['runs']
    out['sameIndices']={str(index):{arm:[round(r['first']['ticks'][index]*1000/r['first']['tickFrequency'],4)
        for r in normal if r['arm']==arm] for arm in ('v4','v5')} for index in sorted(watches)}
    a.output.write_text(json.dumps(out,indent=2)+'\n')


if __name__=='__main__':main()
