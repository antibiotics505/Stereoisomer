"""Reopen space-ledger samples with the complete production panel, sheet and receipt readers."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from run import build, HERE


def verify(dotnet, dll, store, report, corpus):
    # Private install name exercises the ordinary provider constructor. The hard
    # link avoids copying a multi-GB stopped store. The test invokes only readers;
    # SQLite's temporary sidecars live separately from the measured installation.
    source=store.resolve()/'fits.sqlite3'
    wal=Path(str(source)+'-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Checkpoint and close the offline capacity fixture before verification')
    before=source.stat()
    with tempfile.TemporaryDirectory(prefix='fit-scale-read-',dir=source.parent.parent) as snapshot:
        local=Path(snapshot)/'ClothingFitCache59'
        local.mkdir()
        (local/'fits.sqlite3').hardlink_to(source)
        output=subprocess.check_output([dotnet,dll,snapshot,report,corpus],text=True)
    after=source.stat()
    if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
        raise RuntimeError('Read-only verification changed the capacity database')
    result=json.loads(output.strip().splitlines()[-1])
    print(json.dumps(result),flush=True)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('core','caller','corpus'):
        p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--case',nargs=2,action='append',type=Path,metavar=('STORE','REPORT'),
                   help='Additional snapshot/report pair using the same solver corpus')
    p.add_argument('--store',type=Path)
    p.add_argument('--report',type=Path)
    p.add_argument('--output',type=Path)
    p.add_argument('--dotnet',default='dotnet')
    a=p.parse_args()
    cases=a.case or []
    if a.store is not None and a.report is not None:cases=[(a.store,a.report),*cases]
    if (a.store is None)!=(a.report is None) or not cases:p.error('Supply --store and --report, or one or more --case pairs')
    with tempfile.TemporaryDirectory(prefix='fit-scale-check-') as tmp:
        dll=build(a,Path(tmp))
        src=dll.parents[3]
        shutil.copy(HERE/'OutfitScaleChecks.cs',src)
        project=src/'Runner.csproj'
        project.write_text(project.read_text().replace('>Program</StartupObject>','>OutfitScaleChecks</StartupObject>'))
        subprocess.run([a.dotnet,'build',project,'--no-restore','-v','quiet','-c','Release','-p:UseSharedCompilation=false'],check=True)
        rows=[]
        for store,report in cases:
            rows.append(dict(store=store.name,report=report.name,**verify(a.dotnet,dll,store,report,a.corpus)))
            if a.output:a.output.write_text(json.dumps(rows,indent=2)+'\n')


if __name__=='__main__':main()
