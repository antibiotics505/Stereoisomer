"""Compare bytes of every public independent solve with its persisted payload and count cross-key sharing."""
import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from installed_verify import stopped_state
from matched_fixture import dump, geometry_file
from scale_compare import connect


def role(db, column):
    # Column names are the fixed internal roles passed below.
    rows = list(db.execute(f"""SELECT d.id,length(d.data),count(*)
        FROM fits f JOIN payloads d ON d.id=f.{column} GROUP BY d.id"""))
    unique = sum(size for _,size,_ in rows)
    repeated = sum(size*n for _,size,n in rows)
    return dict(references=sum(n for _,_,n in rows), distinctPackets=len(rows),
                distinctPacketBytes=unique, summedReferenceBytes=repeated, alreadySharedBytes=repeated-unique)


def inventory(dbpath, manifest):
    source = json.loads(manifest.read_text())['rows']
    with closing(connect(dbpath)) as db:
        records = {addr[1:].hex().upper():(key.hex().upper(),fmt,p,b,h)
                   for addr,key,fmt,p,b,h in db.execute('SELECT addr,k,fmt,p,b,h FROM fits')}
        if len(records) != len(source) or len({r[0] for r in records.values()}) != len(source):
            raise ValueError('Expected a store of independently solved, distinct full keys')
        # Python bytes keys bucket by hash but compare every byte on equality.
        bodies = defaultdict(set)
        bases = defaultdict(set)
        flat_outputs = defaultdict(set)
        for row in source:
            key,fmt,p,b,h = records[row['slotId']]
            if (row['key'],row['format']) != (key,fmt) or h is None:
                raise ValueError('Solver row or receipt missing')
            body = geometry_file(manifest.parent,row['body']).read_bytes()
            flat = geometry_file(manifest.parent,row['result']).read_bytes()
            if len(flat) != 24*row['vertices'] or (fmt==5 and flat!=body):
                raise ValueError('Flat position/normal oracle has wrong length or panel contents')
            flat_outputs[flat].add((fmt,body,p,b))
            bodies[fmt,body].add((p,b))
            if b is not None:
                basis = geometry_file(manifest.parent,row['source']).read_bytes()
                bases[basis].add(b)
        ledger = {label:role(db,column) for label,column in [('primary','p'),('basis','b'),('history','h')]}
        return dict(rows=len(source), exactNormalizedBodies=len(bodies), exactMaterializedBases=len(bases),
                    exactFlatPositionNormalStreams=len(flat_outputs), flatDuplicateExcess=len(source)-len(flat_outputs),
                    equalFlatStreamsWithMultipleFormatsOrBodiesOrPacketRefs=sum(len(s)>1 for s in flat_outputs.values()),
                    equalBodiesWithMultipleStoredRepresentations=sum(len(s)>1 for s in bodies.values()),
                    equalBasesWithMultipleStoredRepresentations=sum(len(s)>1 for s in bases.values()),
                    roles=ledger, fileBytes=dbpath.stat().st_size, allocatedBytes=dbpath.stat().st_blocks*512)


def actual_writers(work, report):
    result = {}
    for route, values in json.loads(report.read_text()).items():
        positive = work/(route+'-positive')
        folder = positive/'outer'
        witness = values['production']
        seed, first, second = witness['seed'], *witness['cases']['outer']
        # Original and outer are independently keyed real solves; the new save reopens the latter.
        bits = (positive/'base/geometry.bin').read_bytes()
        if ((folder/'1.bin').read_bytes() != bits or (folder/'2.bin').read_bytes() != bits
                or seed['key'] == first['key'] or seed['slot'] == first['slot']
                or (seed['origin'],seed['writes'],first['origin'],first['writes'],second['origin'],second['writes'])
                    != ('solve',1,'solve',1,'disk',0)):
            raise ValueError('Expected a bit-exact first-party pair of real publications and cross-save read')
        with closing(connect(folder/'install/ClothingFitCache59/fits.sqlite3')) as db:
            rows = list(db.execute('SELECT hex(k),hex(addr),fmt,p,b,h,stamp FROM fits ORDER BY addr'))
            if (len(rows)!=2 or {r[0] for r in rows}!={seed['key'],first['key']}
                    or len({(r[3],r[4]) for r in rows})!=1 or len({r[6] for r in rows})!=2):
                raise ValueError('Real full keys failed to share payload/basis or had aliased row authentication')
            result[route] = dict(rows=2, distinctKeys=2, differentAuthenticatedStamps=True,
                equalSolverBytes=len(bits), geometrySha256=hashlib.sha256(bits).hexdigest(),
                firstWrite=first['writes'], nextSaveWrite=second['writes'],
                primary=role(db,'p'), basis=role(db,'b'), sourceHashes=values['sourceHashes'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('manifest','database','fixture-work','writer-work','writer-report','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--dotnet', default='dotnet')
    a = parser.parse_args()
    # The input is small and closed. All reader recovery and OS sidecars belong to the scratch copy.
    before = stopped_state(a.database)
    out = inventory(a.database, a.manifest)
    executable, = (a.fixture_work/'runner').glob('src-candidate/bin/Release/net*/Runner.dll')
    with tempfile.TemporaryDirectory(prefix='fit-cross-key-',dir=a.fixture_work) as tmp:
        root = Path(tmp)
        directory = root/'install/ClothingFitCache59'
        directory.mkdir(parents=True)
        shutil.copyfile(a.database,directory/'fits.sqlite3')
        observed = subprocess.run([a.dotnet,executable,root,'read-packets',a.manifest.parent],
                                  capture_output=True,text=True)
        if observed.returncode or int(observed.stdout.splitlines()[-1])!=out['rows']:
            raise ValueError('Independent decoded geometry, basis or receipt verification failed: '+observed.stderr)
    if stopped_state(a.database)!=before:
        raise ValueError('Source changed during inventory')
    out.update(actualProviderRowsCompared=out['rows'], actualFullAndBasisBytesCompared=True,
               writerExperiments=actual_writers(a.writer_work,a.writer_report),
               scope='Reference totals count repeated packet content, not SQLite page bytes. '
                     'The measured ext4 allocation includes all rows, indexes and pages. '
                     'Equality is scoped to complete normalized geometry and materialized bases in this small corpus.')
    dump(a.output,out)


if __name__ == '__main__':
    main()
