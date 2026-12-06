"""Compare the complete surfaces given by two public production sources with the same layered frame fixture."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import allocation_handoff
import allocation_summary
import identity
import provider_ab

def comparison(a):
    d=a.work/'bits'
    shutil.copytree(a.after.parents[3],d,ignore=shutil.ignore_patterns('bin','obj'))
    def raw(repo):return (repo/'Source/GarmentEnvelope59.cs').read_text()
    # The layered frame probe adds only the allocation scope at the constructor boundary.
    instrument='using var measuredAllocationScope=new global::AllocationWitness.Scope(2);\n\n'
    for binary,repo in ((a.before,a.before_caller),(a.after,a.caller)):
        source=(binary.parents[3]/'GarmentEnvelope59.cs').read_text()
        if source.count(instrument)!=1 or source.replace(instrument,'')!=raw(repo):
            raise ValueError('Frame binary source differs from the supplied production envelope')
    reference=raw(a.before_caller).split('// Small constrained chain.')[0].replace('GarmentEnvelope59','PreviousEnvelope')
    (d/'PreviousEnvelope.cs').write_text(reference)
    bits=Path(__file__).with_name('EnvelopeBits.cs').read_text()
    pairs=[]
    for file,var in [('BookGarment.cs','card'),('RatkinEmotes.cs','mesh')]:
        code=(a.caller/'Source'/file).read_text()
        def expr(field):
            return re.search(r'\b'+var+r'\.'+field+r'=(new\[\]\{[^;]+\});',code).group(1)
        pairs.append('Compare('+expr('vertices')+','+expr('triangles')+');')
    (d/'EnvelopeBits.cs').write_text(bits.replace('// INSERT_PUBLIC_MESHES','\n'.join(pairs)))
    provider_ab.change(d/'Runner.csproj','<StartupObject>FramePerf','<StartupObject>EnvelopeBits')
    identity.compile_project(a.dotnet,d/'Runner.csproj')
    binary=d/a.after.relative_to(a.after.parents[3])
    cmd=[a.dotnet,binary,a.after.parents[3]/'witnesses.json',a.manifest.parent]
    normal=dict(os.environ,DOTNET_TieredCompilation='0',DOTNET_JitDisasm='RatkinFacePlaybackTest.PreviousEnvelope:.ctor RatkinFacePlaybackTest.GarmentEnvelope59:.ctor',
                DOTNET_JitStdOutFile=str((a.work/'optimized-jit.txt').resolve()))
    result=subprocess.check_output(cmd,text=True,env=normal)
    report=json.loads(result.splitlines()[-1])
    (a.work/'bits.json').write_text(json.dumps(report,indent=2)+'\n')
    # Change just one runtime unit vector and verify that the table comparison detects it.
    negative=subprocess.run(cmd,text=True,capture_output=True,env=dict(os.environ,RAY_TABLE_NEGATIVE='1'),cwd=a.work)
    if negative.returncode!=42 or 'table radius differs' not in negative.stderr:
        raise ValueError('Perturbed unit ray escaped the bit check')
    (a.work/'wrong-ray.log').write_text(negative.stderr)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['work','before-caller','caller','before','after','manifest']:
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--background',type=Path)
    p.add_argument('--output',type=Path)
    p.add_argument('--dotnet',default='dotnet');p.add_argument('--repeats',type=int,default=3)
    p.add_argument('--check-only',action='store_true')
    a=p.parse_args()
    if not a.check_only and (not a.background or not a.output):p.error('Provide the stopped background and result path for timing')
    for n in ['work','before_caller','caller','before','after','manifest','background','output']:
        if getattr(a,n) is not None:setattr(a,n,getattr(a,n).resolve())
    a.work.mkdir(parents=True)
    comparison(a)
    if a.check_only:return
    a.rows,a.vertices,a.period_ms,a.burst=96,256,8,4
    # Both supplied binaries have the real dispatcher and weak owners. The standard
    # UAT/port ownership expectations differ. Check these two equal weak controls below.
    a.layered=False;a.opt_in=None
    d=a.work/'variants/candidate';d.mkdir(parents=True)
    shutil.copy2(a.before.parents[3]/'witnesses.json',d)
    variants={'E':str(a.before),'F':str(a.after)}
    allocation_handoff.measure(a,variants)
    doc=json.loads(a.output.read_text())
    for row in doc['diagnostic']:
        life=row['layerLifetime']
        if not (life['selections']==life['shared']==life['sameParts']==life['sameSurfaces']==a.rows and life['switchedParts']==life['switchedSurfaces']==1
                and life['releasedParts']==life['releasedSurfaces']==0 and life['heldShare']):
            raise ValueError('Layer ownership changed')
    (a.work/'trial-summary.json').write_text(json.dumps(allocation_summary.summarize(doc),indent=2)+'\n')
    (a.work/'trial-provenance.json').write_text(json.dumps(allocation_handoff.provenance(variants,a.manifest),indent=2)+'\n')

if __name__=='__main__':main()
