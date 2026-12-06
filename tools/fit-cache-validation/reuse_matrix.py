"""Factorial layout control using closed real-solver packet templates.

At the first tier every complete input wardrobe is visited exactly once. Subsequent
tiers materialize new outfit addresses from the same source/result pool. This
is a space measurement; elapsed bulk-loader time is not gameplay latency.
"""
import argparse
import copy
import itertools
import json
from pathlib import Path
import outfit_scale


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('manifest','source-db','work','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--tiers',nargs='+',type=int,default=[10000,100000])
    parser.add_argument('--samples-per-tier',type=int,default=12)
    parser.add_argument('--cache-mib',type=int,default=192)
    parser.add_argument('--compact-history',action='store_true')
    parser.add_argument('--compact-receipt',action='store_true')
    parser.add_argument('--pause-file',type=Path)
    args=parser.parse_args()
    rows=json.loads(args.manifest.read_text())['rows']
    templates={(row['shape'],tuple(row['outfit'])) for row in rows if row['completeOutfit']}
    if not templates:raise ValueError('No complete solver outputs')
    args.tiers=sorted({len(templates),*(n for n in args.tiers if n>=len(templates))})
    report=dict(source=str(args.manifest),measuredTemplates=len(templates),
                uniqueSourceMeshes=len({r['source'] for r in rows if r['completeOutfit']}),
                uniqueSolvedBodies=len({r['body'] for r in rows if r['completeOutfit']}),arms={})
    args.work.mkdir(parents=True,exist_ok=True)
    for body,cadence,unique in itertools.product(('shared','observed'),(0,1),(False,True)):
        a=copy.copy(args)
        a.body_reuse=body
        a.history_cadence=cadence
        a.unique_labels=unique
        a.history_quality=3
        a.distinct_apparel=True
        a.page_bytes=None
        a.rowid_fits=False
        a.resume_held=False
        name=f"{body}-{'changing' if cadence else 'held'}-{'unique' if unique else 'shared'}-names"
        a.work=args.work/name;a.output=args.work/(name+'.json')
        outfit_scale.run(a)
        d=json.loads(a.output.read_text())
        report['arms'][name]=dict(report=a.output.name,tiers=d['tiers'],sampledRows=len(d['samples']))
        args.output.write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
