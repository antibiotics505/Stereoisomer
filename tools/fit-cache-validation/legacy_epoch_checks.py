"""Exercise source retirement and fresh-process recovery with actual public V1-generated files."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from run import HERE, build, invoke, roots

OLD = 'ce8c0fd0592fb8ca58544d0b0f3206adc0f89520'
UAT = '8cdbf37ab8d76a4cb1ac1a00c429b72af4f4aeeb'
SEED_ROWS = 8


def run(a, dll, mode, paths):
    proc=subprocess.run(invoke(a,dll,mode,paths,SEED_ROWS,16,2),capture_output=True,text=True,timeout=25)
    if proc.returncode:
        raise RuntimeError(f'{mode}: {proc.stderr or proc.stdout}')
    return json.loads(proc.stdout.splitlines()[-1])


def prepare(a, folder, prior):
    folder.mkdir()
    opt=copy.copy(a)
    if prior:
        opt.caller=folder/'old-caller'
        names=subprocess.check_output(['git','-C',a.caller,'ls-tree','-r','--name-only',OLD,'Source'],text=True)
        for name in names.splitlines():
            if Path(name).name.startswith(('FitWork','FitStore')):
                out=opt.caller/name
                out.parent.mkdir(parents=True,exist_ok=True)
                out.write_bytes(subprocess.check_output(['git','-C',a.caller,'show',OLD+':'+name]))
    dll=build(opt,folder)
    src=dll.parents[3]
    shutil.copy2(HERE/'LegacyEpochChecks.cs',src)
    project=src/'Runner.csproj'
    project.write_text(project.read_text().replace('<StartupObject>Program<','<StartupObject>LegacyEpochChecks<'))
    proc=subprocess.run([a.dotnet,'build',project,'-c','Release','--no-restore','-v','quiet'],
                        text=True,capture_output=True)
    if proc.returncode:raise RuntimeError(proc.stdout+proc.stderr)
    return dll


def state(root):
    if not root.is_dir():return {}
    result={}
    for p in sorted(root.iterdir()):
        if p.is_symlink():val='symlink:'+os.readlink(p)
        elif p.is_dir():val='directory'
        else:
            try:val=hashlib.sha256(p.read_bytes()).hexdigest()
            except PermissionError:val='unreadable:'+str(p.stat().st_size)+':'+str(p.stat().st_mtime_ns)
        result[p.name]=val
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('caller','core','work','output'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet')
    a=p.parse_args()
    a.work=a.work.resolve()
    a.work.mkdir(parents=True,exist_ok=False)
    base=build(a,a.work,True)
    # The pinned UAT V1 writer must match the version for this report.
    uat=subprocess.check_output(['git','-C',a.caller,'show',UAT+':Source/FitStore.cs'])
    if uat!=(base.parents[3]/'FitStore.cs').read_bytes():
        raise ValueError('Seed writer differs from the specified official UAT')
    seed=roots(a.work,'uat')
    run(a,base,'seed',seed)
    oracle=run(a,base,'receipt-windows',seed)
    src=seed[1]/'ClothingFitCache59'
    assert len(list(src.glob('*.fit')))==SEED_ROWS and not (src/'epoch').exists()
    result={'oldCaller':OLD,'uatV1':UAT,'v1WriterSha256':hashlib.sha256(uat).hexdigest(),'cases':{}}
    def case(label,kind):
        paths=roots(a.work,label)
        root=paths[1]/src.name
        shutil.copytree(src,root)
        epoch=root/'epoch'
        if kind=='directory':epoch.mkdir()
        elif kind=='link':
            target=paths[1]/'target';target.write_text('0')
            epoch.symlink_to(target)
        elif kind=='oversize':epoch.write_text('0'*40)
        elif kind=='unreadable':
            epoch.write_text('0');epoch.chmod(0)
        elif kind=='negative':epoch.write_text('-1')
        elif kind=='metadata':
            for f in root.glob('*.fit'):f.unlink()
            epoch.write_text('torn')
        else:epoch.write_text('torn')
        return paths,root
    for arm,prior in [('old',True),('fixed',False)]:
        dll=prepare(a,a.work/arm,prior)
        cases=result['cases'][arm]={}
        kinds=['torn','directory','oversize','negative','metadata']
        if os.name!='nt':
            kinds.append('link')
            if os.geteuid()!=0:kinds.append('unreadable')
        for kind in kinds:
            for mode in ('menu','target','background') if kind in ('torn','directory') else ('menu',):
                paths,root=case(arm+'-'+kind+'-'+mode,kind)
                before=state(root)
                outcome=run(a,dll,mode,paths)
                after=state(root)
                kept=before==after
                if not prior and (not kept or outcome.get('hit') or outcome.get('menuException') or outcome.get('MigrationComplete') or outcome.get('rows')):
                    raise RuntimeError(f'{arm}/{kind}/{mode}: unauthorized hit, mutation or retirement')
                if prior and kind=='torn' and kept:
                    raise RuntimeError(f'Old failure did not reproduce for {mode}')
                cases[kind+'-'+mode]={'fitsBefore':sum(k.endswith('.fit') for k in before),
                                     'fitsAfter':sum(k.endswith('.fit') for k in after),'sourceIdentical':kept,**outcome}
                if kind=='unreadable' and (root/'epoch').exists():
                    (root/'epoch').chmod(0o600)
                    if (root/'epoch').read_bytes()!=b'0':raise ValueError('Unreadable marker modified')
                if not prior and kind=='torn' and mode=='background':
                    live=run(a,dll,'live',paths)
                    if not all(live[k] for k in ('saved','hit','ordered','menu')) or state(root)!=before:
                        raise ValueError('Live installation blocked or legacy source changed')
                    cases['independentV2']=live
                    (root/'epoch').write_text('0')
                    second=run(a,dll,'background',paths)
                    if not second['MigrationComplete'] or root.exists():
                        raise ValueError('Repaired epoch did not resume and retire')
                    other=(paths[0],a.work/'different-save')
                    other[1].mkdir()
                    saved=run(a,dll,'receipt-windows',other)
                    by_id={r['Id']:r for r in saved}
                    if len(by_id)!=len(oracle)+1 or any(by_id[r['Id']]!=r for r in oracle):
                        raise ValueError('Reopened exact receipt/history differs from UAT')
                    verified=run(a,dll,'bench',other)
                    cases['repaired']={'sameReceiptsAndHistories':len(oracle),
                                      'crossSaveBitExactGeometry':verified['firstHits'],**second}
        paths,root=case(arm+'-final','metadata')
        marker=root/'epoch'
        marker.write_text('0')
        before=state(root)
        before['epoch']=hashlib.sha256(b'torn').hexdigest()
        last=run(a,dll,'final-metadata',paths)
        same=state(root)==before
        if last['refused']!=same or same==prior:raise ValueError('Final cleanup fence not observed')
        cases['changedAfterLastBatch']={'metadataPreserved':same,**last}
        if not prior:
            paths,root=case(arm+'-clear','torn')
            cases['confirmedClear']=run(a,dll,'clear',paths)
            if root.exists() or cases['confirmedClear']!={'epoch':1,'miss':True}:
                raise ValueError('Durable V2 clear no longer fences V1')
            for label,epoch_value,expected in [('genesis',None,8),('valid-superseded','1',0)]:
                paths,root=case(arm+'-'+label,'torn')
                if epoch_value is None:(root/'epoch').unlink()
                else:(root/'epoch').write_text(epoch_value)
                check=run(a,dll,'menu',paths)
                if root.exists() or check['rows']!=expected or not check['MigrationComplete']:
                    raise ValueError('Changed authorized migration: '+label)
                cases[label]=check
            nonzero=roots(a.work,'uat-epoch-7')
            legacy=nonzero[1]/src.name
            legacy.mkdir()
            (legacy/'epoch').write_text('7')
            run(a,base,'seed',nonzero)
            check=run(a,dll,'menu',nonzero)
            if legacy.exists() or check['rows']!=SEED_ROWS or not check['MigrationComplete']:
                raise ValueError('Valid nonzero V1 generation was not imported')
            verified=run(a,dll,'bench',nonzero)
            cases['validNonzero']={'legacyEpoch':7,'bitExact':verified['firstHits'],**check}
    result['newLegacyModuleSha256']=hashlib.sha256((a.caller/'Source/FitStore.Legacy.cs').read_bytes()).hexdigest()
    a.output.write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':main()
