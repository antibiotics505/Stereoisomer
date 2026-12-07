"""File-page-controlled migration contrasts on one frozen provider/seed; attribute slow owner intervals and worker IO."""
import argparse
import json
import os
from pathlib import Path
import shutil
import contour_migration
import foreground_tail
import identity
import import_interventions
from point_native_calls import change

HERE=Path(__file__).resolve().parent


def prepare(a):
    catalog=json.loads(a.catalog.read_text())[a.arm]
    seed=import_interventions.make_runner(a,catalog,True)
    src=Path(seed['runner']).parents[3]
    shutil.copy2(HERE/'MigrationFrameIo.cs',src)
    code=src/'OwnerLatency.cs'
    change(code,'wait=WaitMs();gcp=','beforeFrame=IoCount.Sample();wait=WaitMs();gcp=')
    change(code,'studyFrames.Add(new[]{','frameIo.Add(IoCount.Sample().Since(beforeFrame));\n        studyFrames.Add(new[]{')
    change(code,'readonly string? op;','readonly string? op;\n        readonly IoCount ioStart;')
    change(code,'op=name;wait0=','op=name;ioStart=IoCount.Sample();wait0=')
    change(code,'if(op=="archive")asyncSlices.Enqueue(row);','operationIo.Enqueue(new{op,begin=began-start,end=end-start,io=IoCount.Sample().Since(ioStart)});\n            if(op=="archive")asyncSlices.Enqueue(row);')
    change(code,'frames=studyFrames,','ioFields=new[]{"blockReadBytes","blockWriteBytes","threadAllocated","processAllocated"},frameIo,operationIo=operationIo.ToArray(),frames=studyFrames,')
    identity.compile_project(a.dotnet,src/'Runner.csproj')
    seed['runnerSha']=foreground_tail.hashfile(Path(seed['runner']))
    (a.work/'diagnostic.json').write_text(json.dumps(seed))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('catalog','build','work','output'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--arm',default='V4');p.add_argument('--dotnet',default='dotnet')
    p.add_argument('--prepare',action='store_true');p.add_argument('--repeats',type=int,default=2)
    p.add_argument('--pages',choices=('warm','evict'),default='evict',help='Verified Linux file-page state before the initial and first cross-profile process')
    p.add_argument('--contrast',choices=('priming','visible','transaction'),default='visible')
    a=p.parse_args();a.work=a.work.resolve();a.work.mkdir(exist_ok=True,parents=True)
    a.build=a.build.resolve();a.rows,a.vertices,a.period_ms,a.burst,a.archive_rows,a.archive_vertices=96,256,8,4,256,1024
    if a.prepare:prepare(a);return
    seed=json.loads((a.work/'diagnostic.json').read_text());os.environ['FIT_WAIT_PROBE']='1'
    pair=import_interventions.PAIRS[a.contrast];out=dict(pair=a.contrast,pagePolicy=a.pages,schema=seed['schema'],seed=seed['seedSha'],runner=seed['runnerSha'],cases=[])
    for i in range(1,a.repeats+1):
        for order,arms in [('AB',pair),('BA',tuple(reversed(pair)))]:
            for arm in arms:
                os.environ['FIT_IMPORT_INTERVENTION']=arm
                # The independently opened save has no archive. A transaction-hold test there would wait for nonexistent work.
                reopen=None if a.contrast=='transaction' else a.pages
                row=contour_migration.measured(a,arm,seed,record_history_changes=True,page_policy=a.pages,reopen_policy=reopen)
                row.update(trial=i,order=order);out['cases'].append(row)
                a.output.write_text(json.dumps(out,separators=(',',':'))+'\n')
                if arm=='coupled-owner' and not row['expectedMix']:
                    row['failedMixGate']=True
                    # The deliberate coupling can cause a failed hit. Keep that result and test the monitor independently.
                    import_interventions.check(dict(row,expectedMix=True),arm)
                    a.output.write_text(json.dumps(out,separators=(',',':'))+'\n')
                else:import_interventions.check(row,arm)
                if row['changedIncumbentHistories']:raise ValueError('Incumbent history changed')
                print(i,order,arm,max(row['owner']),flush=True)


if __name__=='__main__':main()
