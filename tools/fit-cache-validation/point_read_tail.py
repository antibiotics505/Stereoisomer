"""Individual same-address V4/V5 reads, isolated JIT controls and stage diagnostics on Linux."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from installed_verify import stopped_state
from template_points import rows, residency
from run import build

HERE=Path(__file__).resolve().parent
MARKERS=(
    (1,'var db = worker.HasValue ? TakeWorkerReader'),
    (2,'using (var row = db.PrepareProbe(Probe(db.Schema)))'),
    (3,'if (!row.Next()) throw new IOException("Unknown fit database generation or schema");'),
    (4,'epoch = row.Int(11);'),
    (5,'ReturnReader(db);'),
    (6,'if (payload == null || !Same(SHA256.HashData(payload),entry!.PayloadHash)) return null;'),
    (7,'basis = source;'),
)


def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def compile_probes(a):
    root=a.work
    scaffold=root/'scaffold'
    scaffold.mkdir()
    generated=build(a,scaffold).parents[3]
    for kind in ('normal','diagnostic'):
        project=root/kind
        shutil.copytree(generated,project,ignore=shutil.ignore_patterns('bin','obj'))
        shutil.copy2(HERE/'PointReadTail.cs',project)
        cfg=project/'Runner.csproj'
        cfg.write_text(cfg.read_text().replace('>Program</StartupObject>','>PointReadTail</StartupObject>'))
        src=project/'FitCacheDatabaseV2.cs'
        if kind=='diagnostic':
            body=src.read_text();start=body.index('    byte[]? ReadSnapshot(');end=body.index('    FitSqlite? TakeWorkerReader(',start)
            method=body[start:end]
            for i,marker in MARKERS:
                if method.count(marker)!=1:raise ValueError('Ambiguous diagnostic stage '+marker)
                method=method.replace(marker,f'global::PointReadTail.Mark({i});\n            '+marker)
            src.write_text(body[:start]+method+body[end:])
        subprocess.run([a.dotnet,'build',cfg,'-c','Release','-v','quiet','-p:UseSharedCompilation=false'],check=True)
    if a.sample:shutil.copy2(a.sample,root/'targets.json')
    else:(root/'targets.json').write_text(json.dumps(rows(a.v4,4096)))
    if a.prime_v4:(root/'prime.json').write_text(json.dumps(rows(a.prime_v4,8)))
    proof=dict(oracle=digest(root/'targets.json'),primeOracle=digest(root/'prime.json') if a.prime_v4 else None,
        production={p.name:digest(p) for p in [a.core/'SharedCore/Source'/n for n in ('FitCacheDatabaseV2.cs','FitGeometryEncoding.cs','FitSqlite.cs')]},
        programs={k:digest(next((root/k/'bin/Release').glob('net*/Runner.dll'))) for k in ('normal','diagnostic')},
        compiler=subprocess.check_output([a.dotnet,'--version'],text=True).strip())
    (root/'compiled.json').write_text(json.dumps(proof,indent=2))


def pass_info(row):
    data=sorted(row['ticks']);f=row['tickFrequency'];n=len(data)
    from math import ceil
    return [round(data[ceil(n*q)-1]*1000/f,4) for q in (.5,.95,.99,1)]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('core','caller','v4','v5','work'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet')
    for key in ('sample','prime-v4','prime-v5','output'):p.add_argument('--'+key,type=Path)
    p.add_argument('--prepare',action='store_true')
    p.add_argument('--mode',choices=('normal','diagnostic','primed','controls'),default='normal')
    p.add_argument('--trials',type=int,default=3)
    a=p.parse_args();a.work=a.work.resolve();a.work.mkdir(exist_ok=True,parents=True)
    if a.prepare:compile_probes(a);return
    if a.output is None:p.error('missing --output')
    if a.mode=='primed' and not (a.prime_v4 and a.prime_v5):p.error('independent primer databases required')
    proof=json.loads((a.work/'compiled.json').read_text())
    if proof['oracle']!=digest(a.work/'targets.json'):raise ValueError('Oracle changed')
    kind='diagnostic' if a.mode in ('controls','diagnostic') else 'normal'
    exe=next((a.work/kind/'bin/Release').glob('net*/Runner.dll'))
    if digest(exe)!=proof['programs'][kind]:raise ValueError('Unrecognized measurement executable')
    out=dict(proof=proof,mode=a.mode,delayAccounting=Path('/proc/sys/kernel/task_delayacct').read_text().strip()
             if Path('/proc/sys/kernel/task_delayacct').exists() else None,runs=[])
    for i in range(a.trials):
        for order,schemas in [('AB',('v4','v5')),('BA',('v5','v4'))]:
            for version in schemas:
                path=getattr(a,version).resolve()
                before=stopped_state(path)
                filename=a.work/'targets.json'
                control='none'
                if a.mode=='controls':
                    filename=a.work/'short.json';filename.write_text(json.dumps(json.loads((a.work/'targets.json').read_text())[:96]))
                    control={'AB':'sleep','BA':'collect'}[order]
                cmd=[a.dotnet,str(exe),str(path.parent),str(filename),kind,control]
                if a.mode=='primed':
                    prime=getattr(a,'prime_'+version).resolve()
                    if prime==path:raise ValueError('Primer must be in an independent installation')
                    cmd.extend([str(prime.parent),str(a.work/'prime.json')])
                with path.open('rb') as f:
                    os.posix_fadvise(f.fileno(),0,0,os.POSIX_FADV_DONTNEED)
                    cold=residency(f)
                    entry=json.loads(subprocess.check_output(cmd,text=True).splitlines()[-1])
                    after=residency(f)
                if before[0]!=stopped_state(path)[0]:raise ValueError('Point reads changed the database')
                entry.update(trial=i+1,order=order,arm=version,control=control,residentBefore=cold,residentAfter=after)
                out['runs'].append(entry)
                a.output.write_text(json.dumps(out,separators=(',',':'))+'\n')
                print(i+1,order,version,cold['resident'],pass_info(entry['first']),flush=True)


if __name__=='__main__':main()
