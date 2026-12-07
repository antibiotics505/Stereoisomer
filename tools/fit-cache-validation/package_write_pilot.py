"""Assemble the one-command pilot from the sealed public storage kit and matching QA source."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

from write_pixel_overlay import prepare

HERE = Path(__file__).resolve().parent


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def assemble(base, core, caller, output):
    proof = json.loads((base/'write-kit.json').read_text())
    if [r['page'] for r in proof['seedLayouts']] != [4096,1024]:
        raise ValueError('Expected the two paired, low-reuse write seeds')
    for name, expected in proof['files'].items():
        if digest(base/name)!=expected:
            raise ValueError('Source kit mismatch: '+name)
    for name, expected in proof['officialSources']['candidate'].items():
        source = caller if name.startswith('Source/') else core
        if digest(source/name)!=expected:
            raise ValueError('Source checkout differs from the write runner: '+name)
    output.mkdir(parents=True,exist_ok=False)
    for name in ['write-kit.json',*proof['files']]:
        dst=output/name
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(base/name,dst)
    for name in ('run_write_pilot.py','WRITE_TAIL_NATIVE.md','WRITE_PILOT.md'):
        shutil.copyfile(HERE/name,output/name)
    shutil.copyfile(HERE/'RunWritePilot.cmd',output/'Run.cmd')
    game=output/'game-tools'
    game.mkdir()
    for name in ('write_window.py','write_pixel_controls.py','write_pixel_audit.py','first_pixel.py','native_pilot.py',
                 'capture_first_pixel.ps1','calibrate_first_pixel.py','FirstPixelCapture.cpp','profile_closed_cache.py'):
        shutil.copyfile(HERE/name,game/name)
    prepare(caller,core,output/'qa-source')
    lines=[digest(f)+'  '+f.relative_to(output).as_posix() for f in sorted(output.rglob('*')) if f.is_file()]
    (output/'files.sha256').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('base','core','caller','output'):
        p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args()
    assemble(a.base.resolve(strict=True),a.core.resolve(strict=True),a.caller.resolve(strict=True),a.output.resolve())
