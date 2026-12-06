"""Linux same-program schema comparison with every loose-fit corpus key or dispersed capacity probes."""
import argparse
import ctypes
from contextlib import closing
import hashlib
import json
import mmap
import os
from pathlib import Path
import random
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import nullcontext

from run import build
from installed_verify import stopped_state

HERE=Path(__file__).resolve().parent


def binary(args,root):
    root.mkdir();exe=build(args,root);src=exe.parents[3];shutil.copy(HERE/'TemplatePoints.cs',src)
    project=src/'Runner.csproj';project.write_text(project.read_text().replace('>Program</StartupObject>','>TemplatePoints</StartupObject>'))
    subprocess.run([args.dotnet,'build',project,'--no-restore','-c','Release','-v','quiet','-p:UseSharedCompilation=false'],check=True,capture_output=True)
    return exe


def rows(source,dispersed):
    stopped_state(source)
    with closing(sqlite3.connect(source.resolve().as_uri()+'?immutable=1',uri=True)) as db:
        if db.execute('PRAGMA user_version').fetchone()!=(4,):raise ValueError('Use schema 4 for the independent sample oracle')
        q='SELECT f.addr,f.k,f.fmt,p.hash,b.hash FROM fits f JOIN objects p ON p.id=f.p LEFT JOIN objects b ON b.id=f.b '
        if dispersed:
            found={}
            for i in range(dispersed):
                addr=b'\x01'+hashlib.sha256(('template-point-'+str(i)).encode()).digest()
                row=db.execute(q+'WHERE addr>=? ORDER BY addr LIMIT 1',(addr,)).fetchone()
                if row:found[row[0]]=row
            data=list(found.values())
        else:data=list(db.execute(q+'ORDER BY f.addr'))
        random.Random(20260119).shuffle(data)
        return [dict(Slot=a[1:].hex().upper(),Key=k.hex().upper(),Format=f,Payload=p.hex().upper(),Basis=b.hex().upper() if b else None) for a,k,f,p,b in data]


def residency(file):
    with mmap.mmap(file.fileno(),0,access=mmap.ACCESS_COPY) as mapping:
        pages=(len(mapping)+mmap.PAGESIZE-1)//mmap.PAGESIZE;vec=(ctypes.c_ubyte*pages)()
        address=ctypes.addressof(ctypes.c_char.from_buffer(mapping));lib=ctypes.CDLL(None,use_errno=True)
        if lib.mincore(ctypes.c_void_p(address),ctypes.c_size_t(len(mapping)),vec)!=0:raise OSError(ctypes.get_errno(),'mincore')
        return dict(pages=pages,resident=sum(b&1 for b in vec))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('core','caller','prior','candidate','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet');p.add_argument('--dispersed',type=int,default=0);p.add_argument('--trials',type=int,default=3)
    p.add_argument('--oracle',type=Path,help='Independent schema-4 sample source when both measured files use schema 5')
    p.add_argument('--prior-binary',type=Path,help='Optional separate prebuilt prior TemplatePoints.dll for runtime-only controls')
    p.add_argument('--prepared',type=Path,help='Save/reuse one prebuilt binary and independent sample for an isolated timing window')
    p.add_argument('--prepare-only',action='store_true')
    a=p.parse_args()
    oracle=a.oracle or a.prior
    if a.prepare_only and not a.prepared:p.error('--prepare-only needs --prepared')
    with (nullcontext(a.prepared) if a.prepared else tempfile.TemporaryDirectory(prefix='template-points-')) as t:
        root=Path(t);root.mkdir(parents=True,exist_ok=True);sample=root/'rows.json';meta=root/'measurement.json'
        if meta.exists():
            config=json.loads(meta.read_text());exe=Path(config['exe'])
            if (config['source']!=str(oracle.resolve()) or config['dispersed']!=a.dispersed or
                    hashlib.sha256(sample.read_bytes()).hexdigest()!=config['sampleSha']):raise ValueError('Prepared oracle mismatch')
            data=json.loads(sample.read_text())
        else:
            exe=binary(a,root/'runner');data=rows(oracle,a.dispersed);sample.write_text(json.dumps(data))
            meta.write_text(json.dumps(dict(source=str(oracle.resolve()),dispersed=a.dispersed,exe=str(exe.resolve()),sampleSha=hashlib.sha256(sample.read_bytes()).hexdigest())))
        if a.prepare_only:return
        source=exe.parents[3]
        runtime={n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in ('FitCacheDatabaseV2.cs','FitGeometryEncoding.cs','FitSqlite.cs','TemplatePoints.cs')}
        population={}
        for arm in ('prior','candidate'):
            with closing(sqlite3.connect(getattr(a,arm).resolve().as_uri()+'?immutable=1',uri=True)) as db:
                version=db.execute('PRAGMA user_version').fetchone()[0]
                linked=(db.execute('SELECT coalesce(sum(refs),0) FROM fit_templates').fetchone()[0] if version==5 else 0)
                population[arm]=dict(schema=version,templateLinkedRows=linked)
        runs=[]
        for i in range(a.trials):
            for pair in [('prior','candidate'),('candidate','prior')]:
                for arm in pair:
                    path=getattr(a,arm);before=stopped_state(path)
                    with path.open('rb') as file:
                        os.posix_fadvise(file.fileno(),0,0,os.POSIX_FADV_DONTNEED);cold=residency(file)
                        result=json.loads(subprocess.check_output([a.dotnet,(a.prior_binary if arm=='prior' and a.prior_binary else exe),path.parent,sample],text=True).splitlines()[-1]);warm=residency(file)
                    if before[0]!=stopped_state(path)[0]:raise ValueError('Read changed the store')
                    runs.append(dict(trial=i,order=list(pair),arm=arm,residentBefore=cold,residentAfter=warm,**result))
                    a.output.write_text(json.dumps(dict(count=len(data),sourceHashes=runtime,priorBinarySha256=(hashlib.sha256(a.prior_binary.read_bytes()).hexdigest() if a.prior_binary else None),dictionaries=population,oracleHash=hashlib.sha256(sample.read_bytes()).hexdigest(),
                        method='Fresh .NET process then exact same process second pass. DONTNEED is a hint; mincore before and after. Point clocks exclude the independent hash oracle, CPU/wall include it. SQLite/OS and JIT combined in first valid bytes.',runs=runs),indent=2)+'\n')


if __name__=='__main__':main()
