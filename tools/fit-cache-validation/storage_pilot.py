"""Run a small, offline storage reproduction using one explicit disposable work directory."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import platform
import shutil
import stat
import subprocess
import sys
import tempfile

KIT = Path(__file__).resolve().parent


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def verify_kit():
    manifest=json.loads((KIT/'storage-kit.json').read_text(encoding='utf-8'))
    for relative,expected in manifest['files'].items():
        path=(KIT/relative).resolve(strict=True)
        if not path.is_relative_to(KIT) or sha256(path)!=expected:
            raise ValueError('Kit checksum differs: '+relative)
    return manifest


def volume_id(directory):
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    mount=ctypes.create_unicode_buffer(32768)
    guid=ctypes.create_unicode_buffer(64)
    fs=ctypes.create_unicode_buffer(256)
    if (not kernel.GetVolumePathNameW(str(directory),mount,len(mount))
        or not kernel.GetVolumeNameForVolumeMountPointW(mount.value,guid,len(guid))
        or not kernel.GetVolumeInformationW(mount.value,None,0,None,None,None,fs,len(fs))):
        raise ctypes.WinError(ctypes.get_last_error())
    return guid.value.casefold(),fs.value.upper()


def windows_destination(path,volume,protected):
    if not path.is_absolute() or len(path.drive)!=2 or path.drive[1]!=':':
        raise ValueError('Select an absolute local drive path for artifacts')
    if path.drive.upper()=='C:' or volume[0]==protected:
        raise ValueError('C: is read-only for pilot artifacts')
    if volume[1]!='NTFS':
        raise ValueError('Select NTFS for the Windows native check')


def check_destination(path):
    if not path.is_absolute() or '..' in path.parts or not path.name:
        raise ValueError('Supply an absolute new child of an existing temporary directory')
    if os.path.lexists(path):
        raise ValueError('The artifact directory already exists')
    parent=path.parent
    if not parent.is_dir():
        raise ValueError('The selected temporary parent must already exist')
    for ancestor in (parent,*parent.parents):
        info=ancestor.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Use a plain temporary parent without redirected path components')
    resolved=parent.resolve(strict=True)/path.name
    if resolved.is_relative_to(KIT):
        raise ValueError('Keep the kit read-only and select a separate temporary directory')
    if os.name=='nt':
        windows_destination(path,volume_id(parent),volume_id(Path('C:/'))[0])
    return resolved


def child_environment(scratch,program):
    # Retain basic OS lookup only. User profiling, CLI logs, diagnostic and package settings
    # from the invoking shell must not redirect a child process outside the selected work area.
    env={k:os.environ[k] for k in ('SystemRoot','WINDIR','LANG','LC_ALL','TZ') if k in os.environ}
    env.update({k:str(scratch) for k in ('TEMP','TMP','TMPDIR','SQLITE_TMPDIR','DOTNET_CLI_HOME',
               'XDG_CACHE_HOME','XDG_CONFIG_HOME','XDG_DATA_HOME','APPDATA','LOCALAPPDATA',
               'NUGET_PACKAGES','DOTNET_BUNDLE_EXTRACT_BASE_DIR')})
    env.update(DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
               DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',DOTNET_NOLOGO='1',
               DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='1',DOTNET_MULTILEVEL_LOOKUP='0',
               PATH=str(program.parent))
    return env


def policy_controls():
    passed=[]
    for name,path,vol in [('direct-C','C:/qa',('system','NTFS')),
                          ('same-volume-alias','Q:/qa',('system','NTFS')),
                          ('wrong-filesystem','Q:/qa',('qa','FAT32'))]:
        try:
            windows_destination(PureWindowsPath(path),vol,'system')
        except ValueError:
            passed.append(name)
        else:
            raise AssertionError('Policy negative accepted: '+name)
    windows_destination(PureWindowsPath('Q:/some/temp'),('qa','NTFS'),'system')
    return passed


def call(program,mode,install,root,env,expected_failure=None):
    label='windows' if os.name=='nt' else 'linux'
    cmd=[program,KIT/'Runner.dll',mode,install,KIT/'cases',label,'storage-smoke','forward','0']
    proc=subprocess.run(cmd,cwd=install.parent,env=env,capture_output=True,text=True,timeout=90)
    if expected_failure:
        if proc.returncode!=2 or expected_failure not in proc.stderr:
            raise RuntimeError(f'{mode}: expected managed rejection missing (exit {proc.returncode})')
        result=dict(rejected=True,expected=expected_failure,exitCode=proc.returncode)
    else:
        if proc.returncode:
            raise RuntimeError(f'{mode}: {proc.stderr[-1800:]}')
        result=json.loads(proc.stdout.strip().splitlines()[-1])
    (root/(mode+'.json')).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


def run(work,program):
    proof=verify_kit()
    path_controls=policy_controls()
    work=check_destination(work)
    work.mkdir(mode=0o700,exist_ok=False)
    with tempfile.TemporaryDirectory(dir=work,prefix='scratch-') as new:
        scratch=Path(new)
        env=child_environment(scratch,program)
        runtimes=subprocess.run([program,'--list-runtimes'],cwd=scratch,env=env,check=True,
                                capture_output=True,text=True,timeout=15).stdout.splitlines()
        available=[s for s in runtimes if s.startswith('Microsoft.NETCore.App 9.')]
        if not available:
            raise RuntimeError('A locally installed x64 .NET 9 runtime is required')
        install=scratch/'install';install.mkdir()
        write=call(program,'write',install,work,env)
        repeat=call(program,'repeat',install,work,env)
        read=call(program,'reopen',install,work,env)
        if (write['db']['rows']!=64 or write['db']['uniqueKeys']!=64 or write['db']['pageSize']!=4096 or
            write['commits']!=64 or repeat['commits']!=0 or repeat['writeOpens']!=0 or
            read['exact']!=64 or read['wrongKeys']!=64 or read['ordered']!=64 or read['commits']!=0):
            raise RuntimeError('Full-key writes, repeated writes or independent readback differ')
        bad=call(program,'bad-history',install,work,env,'Ordered history differs from witness')
        shutil.rmtree(install)
        held_install=scratch/'held';held_install.mkdir()
        held=call(program,'held',held_install,work,env)
        held_read=call(program,'reopen-held',held_install,work,env)
        if held['commits']!=1 or held_read['exact']!=1 or held['queue']['PendingBytes']!=0:
            raise RuntimeError('Held-commit or cancellation control failed')
        shutil.rmtree(held_install)
        detached=scratch/'missing-marker';detached.mkdir()
        missing=call(program,'drop-marker',detached,work,env,'Missing or invalid successful COMMIT markers')
    sys.path.insert(0,str(KIT))
    from native_pilot import summarize
    stages={'foregroundOffer':('issueTick','returnTick'),'issueToCommit':('issueTick','commitReturnTick'),
            'sqliteCommitCall':('commitEnterTick','commitReturnTick')}
    timings={name:summarize([(r[stop]-r[start])*1000/write['stopwatchFrequency'] for r in write['samples']])
             for name,(start,stop) in stages.items()}
    result=dict(platform=platform.system(),python=sys.version.split()[0],runtime=available,provider=read['db'],
                source=proof['sourceRefs'],runnerSha256=proof['files']['Runner.dll'],artifacts=str(work),
                workFilesystem=volume_id(work)[1] if os.name=='nt' else 'Linux',kitAccess='read only',
                temporaryCopiesRemoved=True,windowsPathPolicyGeneratedNegatives=path_controls,
                wrote=write['commits'],repeatCommits=repeat['commits'],exactReadbacks=read['exact'],
                wrongKeyMisses=read['wrongKeys'],orderedRecent=read['ordered'],
                cancelledAbsentAfterReopen=True,wrongHistoryRejected=bad['rejected'],missingCommitRejected=missing['rejected'],
                pendingAtEnd=write['queue']['PendingCount'],milliseconds=timings,
                firstPixelObserved=False,firstPixelTick=None)
    target=work/'result.json'
    target.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return target


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts',required=True,type=Path,help='Fresh child of your explicitly selected temporary directory')
    parser.add_argument('--dotnet',default='dotnet',help='Installed x64 .NET host or its absolute path')
    args=parser.parse_args()
    if sys.version_info < (3,11):
        parser.error('Use an installed Python 3.11 or newer')
    if not (sys.flags.no_site and sys.flags.dont_write_bytecode and sys.flags.isolated):
        parser.error('Launch with Python -I -B -S, or the supplied Run.cmd')
    if sys.platform not in ('win32','linux') or platform.machine().lower() not in ('amd64','x86_64'):
        parser.error('This small native pilot supports Windows or Linux x64')
    host=shutil.which(args.dotnet)
    if not host:
        parser.error('Install or point --dotnet at the local .NET 9 x64 runtime host')
    executable=Path(host).resolve(strict=True)
    if os.name=='nt' and (executable.suffix.lower()!='.exe' or
            'windowsapps' in {part.casefold() for part in executable.parts}):
        parser.error('Use an installed dotnet.exe host, outside application execution aliases')
    print(run(args.artifacts,executable))


if __name__=='__main__':
    main()
