"""Run the small portable writer trial and, when supplied, an independent game observation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

KIT = Path(__file__).resolve().parent


def require_qa_volume(path):
    from native_pilot import volume
    from write_tail import volume_guid
    path = path.resolve()
    existing = path
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    if (not path.drive or path.drive.upper() == 'C:' or
        volume_guid(existing) == volume_guid(Path('C:/')) or volume(existing).upper() != 'NTFS'):
        raise ValueError('The kit and all scratch outputs need a non-C NTFS volume')


def verify_manifest():
    for line in (KIT/'files.sha256').read_text().splitlines():
        expected, name = line.split('  ', 1)
        with (KIT/name).open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != expected:
                raise ValueError('Checksum mismatch: '+name)


def run_game(spec_file, work, env):
    from first_pixel import Capture, audit, identity, read_witness
    from write_pixel_audit import correlate, read_bound_writes
    from write_window import summarize_window
    spec = json.loads(spec_file.read_text(encoding='utf-8-sig'))
    base = spec_file.parent
    for name in ('witness', 'writes'):
        require_qa_volume(base/spec[name])
    if 'record' in spec:
        config = spec['record']
        capture = work/'desktop'
        command = ['powershell.exe', '-NoProfile', '-File', KIT/'game-tools/capture_first_pixel.ps1',
                   '-OutputDirectory', capture]
        fields = {'gamePid':'GameProcessId','x':'X','y':'Y','width':'Width','height':'Height',
                  'seconds':'Seconds','adapter':'Adapter','display':'Display'}
        for name, flag in fields.items():
            if name in config:
                command += ['-'+flag, str(int(config[name]))]
            elif name in ('gamePid','x','y','width','height'):
                raise ValueError('Missing DXGI capture setting '+name)
        subprocess.run(command,check=True,env=env)
        # Both asynchronous recorders emit a beat from the active game every 250 ms.
        time.sleep(1)
    else:
        capture = (base/spec['capture']).resolve(strict=True)
    cap = Capture(capture)
    events = read_bound_writes(cap,spec,base)
    window = summarize_window(events,cap.rows[0]['presentQpc'],cap.rows[-1]['presentQpc'],cap.frequency)
    (work/'game-write-window.json').write_text(json.dumps(window,indent=2)+'\n')
    for phase in spec['phases']:
        if phase['endFrame'] == 'last':
            phase['endFrame'] = len(cap.rows)-1
        if phase['request'] == 'auto':
            hosts = read_witness(base,cap,spec)
            matches = [h for h in hosts if h['state']=='request' and h['actor']==phase['actor'] and
                       h['items']==phase['expectedItems'] and
                       cap.rows[0]['presentQpc']<h['qpc']<=cap.rows[phase['endFrame']]['presentQpc']]
            if not matches or any(identity(h)!=identity(matches[0]) for h in matches):
                raise ValueError('Capture must identify one outfit transition; supply explicit request IDs for a multi-step phase')
            phase['request'] = min(matches,key=lambda h:h['qpc'])['draft']
    visual = audit(cap,spec,base)
    (work/'desktop-frames.json').write_text(json.dumps(visual,indent=2)+'\n')
    result = correlate(cap,spec,base,visual,bound_events=events)
    result['captureWindowWrites'] = window
    # Optional stopped QA copy. Its read-only aggregate scan places sorting scratch beside it.
    if 'closedStore' in spec:
        from profile_closed_cache import sqlite_profile
        source = (base/spec['closedStore']).resolve(strict=True)
        require_qa_volume(source)
        result['closedCachePopulation'] = sqlite_profile(source)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('work',type=Path)
    p.add_argument('game_spec',nargs='?',type=Path)
    p.add_argument('--linux-surrogate',action='store_true')
    p.add_argument('--dotnet',default='dotnet')
    a=p.parse_args()
    if a.linux_surrogate:
        if not sys.platform.startswith('linux') or a.game_spec:
            p.error('Linux mode only accepts headless storage observations')
    elif os.name != 'nt':
        p.error('Use Windows x64 NTFS for the pilot; the Linux surrogate must be explicitly selected')
    work=a.work.resolve()
    if os.name=='nt':
        require_qa_volume(KIT)
        require_qa_volume(work)
    verify_manifest()
    work.mkdir(parents=True,exist_ok=False)
    tmp=work/'temp'
    tmp.mkdir()
    env=dict(os.environ,TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),SQLITE_TMPDIR=str(tmp),
             DOTNET_CLI_HOME=str(tmp),NUGET_PACKAGES=str(tmp/'packages'),PYTHONDONTWRITEBYTECODE='1',
             DOTNET_NOLOGO='1',DOTNET_CLI_TELEMETRY_OPTOUT='1')
    game=None
    if a.game_spec:
        sys.path.insert(0,str(KIT/'game-tools'))
        try:
            game=run_game(a.game_spec.resolve(strict=True),work,env)
        except Exception as error:
            # Preserve independent storage and the capture-window accounting on a visual refusal.
            game=dict(passed=False,error=type(error).__name__,detail=str(error))
            print('Game observation failed: '+str(error),file=sys.stderr)
        (work/'game-writes.json').write_text(json.dumps(game,indent=2)+'\n')
    subprocess.run([sys.executable,'-B',KIT/'write_tail.py','--work',work/'storage','--dotnet',a.dotnet,
                    '--platform','linux' if a.linux_surrogate else 'windows'],check=True,env=env)
    report=json.loads((work/'storage/summary.json').read_text())
    result=dict(storage=report,actualGame=game)
    target=work/'result.json'
    target.write_text(json.dumps(result,indent=2)+'\n')
    print(target)
    if game is not None and not game['passed']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
