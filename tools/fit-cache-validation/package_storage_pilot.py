"""Copy only sealed worker files and solved fixtures into a fresh headless runtime kit."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

HERE=Path(__file__).resolve().parent


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def pack(base,out):
    proof=json.loads((base/'write-kit.json').read_text())
    essential=('Runner.dll','Runner.deps.json','Runner.runtimeconfig.json')
    out.mkdir(parents=True,exist_ok=False)
    cases=json.loads((base/'cases/cases.json').read_text())
    paths={'cases/cases.json',*essential}
    for row in cases:
        for role in ('Body','Source'):
            relative=Path(row[role])
            if relative.parent!=Path('blobs') or relative.suffix!='.bin':
                raise ValueError('Unexpected fixture location')
            paths.add('cases/'+relative.as_posix())
    for name in sorted(paths):
        file=base/name
        if digest(file)!=proof['files'][name]:raise ValueError('Unsealed worker file '+name)
        target=out/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(file,target)
    for name,target in [('storage_pilot.py','storage_pilot.py'),('storage_pilot_controls.py','storage_pilot_controls.py'),('native_pilot.py','native_pilot.py'),
                        ('RunStoragePilot.cmd','Run.cmd'),('STORAGE_PILOT.md','README.md')]:
        shutil.copyfile(HERE/name,out/target)
    receipt={k:proof[k] for k in ('sourceRefs','officialSources','diagnosticSources','sourceManifest')}
    if 'caseSeal' in proof:receipt['caseSeal']=proof['caseSeal']
    receipt['files']={f.relative_to(out).as_posix():digest(f) for f in sorted(out.rglob('*')) if f.is_file()}
    (out/'storage-kit.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    a=p.parse_args()
    pack(a.base.resolve(strict=True),a.out.resolve())
