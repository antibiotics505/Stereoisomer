"""Exercise the sealed storage pilot's read-only inputs, missing dependencies and output boundary."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading


def snapshot(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kit',required=True,type=Path)
    p.add_argument('--work',required=True,type=Path)
    p.add_argument('--dotnet',required=True,type=Path)
    a=p.parse_args()
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        p.error('Run the controls with Python -I -B -S')
    kit=a.kit.resolve(strict=True)
    sys.path.insert(0,str(kit))
    from storage_pilot import check_destination,child_environment
    if not a.work.is_absolute():
        p.error('Supply an absolute fresh --work directory')
    root=a.work
    if os.name=='nt':
        root=check_destination(root)
    root.mkdir(mode=0o700,exist_ok=False)
    guarded=root/'kit'
    shutil.copytree(kit,guarded)
    oracle=snapshot(guarded)
    probe=root/'probe';probe.mkdir()
    hook=probe/'sitecustomize.py'
    hook.write_text("import pathlib; pathlib.Path(__file__).with_name('site-ran').touch()\n")
    active=probe/'host.log'
    app=a.dotnet.resolve(strict=True)
    env=dict(child_environment(probe,app),PYTHONPATH=str(probe),PYTHONPYCACHEPREFIX=str(probe/'pycache'),COREHOST_TRACE='1',
             COREHOST_TRACEFILE=str(active))
    # Activate just the synthetic hook for the positive; never import arbitrary .pth/site startup code.
    subprocess.run([sys.executable,'-I','-B','-S','-c',
                    'import site,sys; sys.path.insert(0,sys.argv[1]); site.execsitecustomize()',probe],
                    check=True,env=env,cwd=probe)
    if not (probe/'site-ran').is_file():raise ValueError('Inactive site write control')
    (probe/'site-ran').unlink()
    subprocess.run([app,'--list-runtimes'],check=True,capture_output=True,env=env,cwd=probe)
    if not active.is_file():raise ValueError('Inactive host write control')
    active.unlink()
    if os.name!='nt':
        for node in [*guarded.rglob('*'),guarded]:
            node.chmod(0o555 if node.is_dir() else 0o444)
        try:
            (guarded/'should-fail').touch(exist_ok=False)
        except PermissionError:
            pass
        else:
            raise ValueError('Need a non-root uid for a genuine read-only input control')
    rejected={}
    def invoke(args,reason=None,cwd=None,kitdir=guarded,host=app):
        proc=subprocess.run([sys.executable,'-I','-B','-S',kitdir/'storage_pilot.py','--dotnet',host,*args],
            capture_output=True,text=True,env=env,cwd=cwd or guarded,timeout=100)
        if reason:
            if proc.returncode==0 or reason not in proc.stderr:raise ValueError((reason,proc.stderr[-800:]))
            return dict(exit=proc.returncode,reason=reason)
        if proc.returncode:raise ValueError(proc.stderr[-1600:])
    try:
        absent=root/'should-stay-absent'
        rejected['missing-artifacts']=invoke([],'required: --artifacts')
        rejected['relative-output']=invoke(['--artifacts','relative-name'],'absolute new child')
        rejected['no-runtime']=invoke(['--artifacts',absent],'local .NET 9',host=root/'absent-host')
        rejected['existing-output']=invoke(['--artifacts',probe],'already exists')
        rejected['inside-kit']=invoke(['--artifacts',guarded/'unused'],'Keep the kit read-only')
        link=root/'redirect'
        try:
            link.symlink_to(probe,target_is_directory=True)
        except OSError as error:
            if os.name!='nt':raise
            rejected['reparse-output']=dict(skipped=str(error))
        else:
            rejected['reparse-output']=invoke(['--artifacts',link/'unused'],'redirected path')
        if os.name=='nt':
            rejected['live-C-output']=invoke(['--artifacts',Path('C:/')/'FitQaReadOnlyProbe-fresh'],
                                              'C: is read-only')
        broken=root/'changed-kit';shutil.copytree(kit,broken)
        with (broken/'cases/cases.json').open('ab') as f:f.write(b' ')
        rejected['tampered-input']=invoke(['--artifacts',absent],'Kit checksum differs',kitdir=broken)
        if absent.exists():raise ValueError('Preflight left artifacts behind')
        work=root/'live';stop=threading.Event();peaks=[]
        def measured():
            maximum=0
            while not stop.wait(.004):
                total=0
                for path in work.glob('**/*'):
                    try:
                        if path.is_file():total+=path.stat().st_size
                    except FileNotFoundError:pass
                maximum=max(maximum,total)
            peaks.append(maximum)
        meter=threading.Thread(target=measured);meter.start()
        try:invoke(['--artifacts',work])
        finally:stop.set();meter.join()
        if (snapshot(guarded)!=oracle or (probe/'site-ran').exists() or active.exists()
                or (probe/'pycache').exists() or any(work.glob('scratch-*'))):
            raise ValueError('Write escaped to kit, startup hook, inherited trace or leaked scratch folder')
        report=dict(platform=sys.platform,refusals=rejected,kitFilesUnchanged=len(oracle),
                    inputPermissions='read-only modes verified by failed write' if os.name!='nt' else 'hashes verified',
                    preflightNoOutputs=True,externalSiteAndHostTracePositiveControls=True,
                    startupHooksOutsideArtifactsSuppressed=True,childTemporaryCopiesRemoved=True,
                    sampledPeakLogicalBytes=peaks[0],retainedLogicalBytes=sum(f.stat().st_size for f in work.iterdir()),
                    peakMethod='4ms polling; sampled lower bound, not exact I/O tracing or peak allocation')
        (root/'controls.json').write_text(json.dumps(report,indent=2)+'\n')
    finally:
        if os.name!='nt':
            for p in [guarded,*guarded.rglob('*')]:
                p.chmod(0o755 if p.is_dir() else 0o644)

if __name__=='__main__':
    main()
