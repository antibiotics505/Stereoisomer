"""Rebuild the candidate against the same engine marker and compare normal empty installs in crossover order."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import allocation_handoff
import first_install_summary
import foreground_tail
import frames


def inputs(a):
    return {str(f.relative_to(root)):foreground_tail.hashfile(f) for root,names in [
        (a.core,['SharedCore/Source/FitCacheDatabaseV2.cs','SharedCore/Source/FitGeometryEncoding.cs','SharedCore/Source/FitSqlite.cs']),
        (a.caller,['Source/FitStore.cs','Source/AutomaticClothingFit59.cs','Source/ClothingFitCache59.cs','Source/GarmentEnvelope59.cs'])]
        for f in (root/n for n in names)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['baseline-runner','core','caller','manifest','work','output']:
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet');p.add_argument('--build-only',action='store_true');p.add_argument('--reuse',action='store_true')
    p.add_argument('--pairs',type=int,default=4)
    a=p.parse_args();a.work=a.work.resolve();a.work.mkdir(parents=True,exist_ok=True)
    a.rows,a.vertices,a.period_ms,a.burst,a.layered=96,256,8,4,True
    before=a.baseline_runner.resolve();base=before.parents[3];meta=a.work/'pair-build.json'
    if not a.reuse:
        frozen=inputs(a)
        after=Path(allocation_handoff.build(a,'candidate',(base/'IsoRim.dll').read_bytes()))
        if frozen!=inputs(a):raise ValueError('Production source changed during compilation')
        if foreground_tail.hashfile(base/'IsoRim.dll')!=foreground_tail.hashfile(after.parents[3]/'IsoRim.dll'):
            raise ValueError('Mismatched engine identity')
        if (base/'witnesses.json').read_bytes()!=(after.parents[3]/'witnesses.json').read_bytes():
            raise ValueError('Different solver witnesses')
        info=dict(after=str(after),sourceHashes=frozen,provenance=allocation_handoff.provenance({'F':str(before),'current':str(after)},a.manifest))
        meta.write_text(json.dumps(info,indent=2)+'\n')
    info=json.loads(meta.read_text())
    if info['sourceHashes']!=inputs(a):raise ValueError('Runner no longer represents the current production inputs')
    if a.build_only:return
    sha=hashlib.sha256()
    for w in json.loads((base/'witnesses.json').read_text())[:a.rows]:sha.update((a.manifest.parent/w['result']).read_bytes())
    expected=sha.hexdigest();runs=[]
    for pair in range(a.pairs):
        arms=[('F',before),('current',Path(info['after']))]
        if pair%2:arms.reverse()
        for arm,exe in arms:
            with tempfile.TemporaryDirectory(dir=a.work) as td:
                t=Path(td);i=t/'install';s=t/'save';i.mkdir();s.mkdir()
                cmd=frames.argv(a,exe,'sheet-contact',(i,s));env=dict(os.environ,FIT_FRAME_TRACE='1',FIT_RECEIPT='public',FIT_ALLOCATION_WITNESS='0')
                proc=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=100)
                if proc.returncode:raise RuntimeError(proc.stderr+proc.stdout[-800:])
                r=json.loads(proc.stdout.splitlines()[-1]);allocation_handoff.check(r,0,expected,a.rows)
                if r['layerLifetime']['selections']!=a.rows:raise ValueError('Layer handoff missing')
                runs.append(dict(case=arm,order='reverse' if pair%2 else 'forward',rep=pair+1,metrics=r))
    if info['sourceHashes']!=inputs(a):raise ValueError('Source changed during the comparison')
    data=dict(runs=runs,digest=expected,sourceHashes=info['sourceHashes'])
    a.output.write_text(json.dumps(data,separators=(',',':')))
    a.output.with_name(a.output.stem+'-summary.json').write_text(json.dumps(first_install_summary.summarize(data),indent=2)+'\n')

if __name__=='__main__':main()
