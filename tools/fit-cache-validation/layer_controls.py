"""Use the real lower selector and swap only the candidate weak table back to its original strong implementation."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import allocation_handoff
import identity
import layer_lifetime
import provider_ab

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('work','caller','port-caller','output'):p.add_argument('--'+arg,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet')
    a=p.parse_args();a.rows=96;a.vertices=256;a.period_ms=8;a.burst=4
    programs=json.loads((a.work/'binaries.json').read_text())
    exe=Path(programs['candidate'])
    records=[]
    with tempfile.TemporaryDirectory(dir=a.work) as temp:
        t=Path(temp)
        mutant=t/'mutant'
        shutil.copytree(exe.parents[3],mutant,ignore=shutil.ignore_patterns('bin','obj'))
        target=mutant/'AutomaticClothingFit59.cs'
        older=(a.port_caller/'Source'/'AutomaticClothingFit59.cs').read_text()
        original=(a.caller/'Source'/'AutomaticClothingFit59.cs').read_text()
        old=layer_lifetime.method(older,'public static GarmentEnvelope59 Envelope(')
        start=original.index('public static GarmentEnvelope59 Envelope(')
        new=original[start:original.index(';',start)+1]
        provider_ab.change(target,'ConditionalWeakTable<Part,GarmentEnvelope59> envelopes','Dictionary<Part,GarmentEnvelope59> envelopes')
        provider_ab.change(target,new,old)
        identity.compile_project(a.dotnet,mutant/'Runner.csproj')
        for name,binary in [('candidate',exe),('restored-strong-only',mutant/exe.relative_to(exe.parents[3]))]:
            install=t/name/'install';saves=t/name/'saves'
            install.mkdir(parents=True);saves.mkdir()
            seed=allocation_handoff.endpoint(a,binary,install,saves,serial=True)
            for i in range(2):
                r=allocation_handoff.endpoint(a,binary,install,saves,diagnostic=True)
                life=r['layerLifetime']
                if r['digest']!=seed['digest'] or r['count']!=r['diskHits'] or r['count']!=a.rows or r['committedThisPhase']:
                    raise ValueError('Did not load identical durable rows')
                if not(life['menuStops']==2 and life['shared']==life['activeParts']==life['activeSurfaces']==life['sameParts']==life['sameSurfaces']==a.rows and life['heldShare']):
                    raise ValueError(f'Live ownership test failed: {life}')
                expected=(1,1,0,0) if name=='candidate' else (a.rows,)*4
                outcome=tuple(life[k] for k in ('switchedParts','switchedSurfaces','releasedParts','releasedSurfaces'))
                if outcome!=expected:raise ValueError(f'Lifetime control: expected {expected}; got {life}')
                records.append(dict(variant=name,trial=i+1,lifetime=life,digest=r['digest'],hits=r['diskHits'],
                    commits=r['committedThisPhase'],runnerSha=hashlib.sha256(binary.read_bytes()).hexdigest(),
                    automaticCompiledSha=hashlib.sha256((binary.parents[3]/'AutomaticClothingFit59.cs').read_bytes()).hexdigest()))
    a.output.write_text(json.dumps(records,indent=2)+'\n')

if __name__=='__main__':main()
