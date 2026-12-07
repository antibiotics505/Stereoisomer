"""Call the real first-party panel key, panel kernel and sheet Fit with single input changes."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import envelope
import rigid
from installed_verify import snapshot
from point_read_tail import digest
from point_native_calls import change

HERE=Path(__file__).resolve().parent


def compile_pair(a,where,route):
    where.mkdir()
    exe,*_=(rigid.stage if route=='panel' else envelope.executable)(a,where,'candidate')
    src=exe.parents[3]
    # The ordinary frame harness adds stopwatch hooks. The identity witness needs exact producer files.
    names=(('FitWork59.cs','ReferencePanelKernel59.cs','RigidClothingFit59.cs') if route=='panel' else
           ('AutomaticClothingFit59.cs','SheetFitWork59.cs','ClothingFitCache59.cs'))+('FitStore.cs',)
    for n in names:shutil.copy2(a.caller/'Source'/n,src/n)
    shutil.copy2(HERE/'writer_key_reuse.cs',src)
    if route=='panel':
        change(src/'RigidChecks.cs','static Geometry Box(','internal static Geometry Box(')
        change(src/'RigidChecks.cs','static (Geometry Geometry,int[] Labels) Plates(','internal static (Geometry Geometry,int[] Labels) Plates(')
    else:
        for n in ('CorpusSheets.cs','CorpusExport.cs'):shutil.copy2(HERE/n,src)
        change(src/'CorpusSheets.cs','static Part Surface(','internal static Part Surface(')
    p=src/'Runner.csproj';s=p.read_text()
    start=s.index('<StartupObject>');end=s.index('</StartupObject>',start)
    s=s[:start]+'<StartupObject>WriterKeyReuse'+s[end:]
    if route=='panel':s=s.replace('</DefineConstants>',';PANEL_WITNESS</DefineConstants>')
    p.write_text(s)
    def compile():
        build=subprocess.run([a.dotnet,'build',p,'--no-restore','-c','Release','-v','quiet','-p:UseSharedCompilation=false'],
                             capture_output=True,text=True)
        if build.returncode:raise RuntimeError(build.stdout+build.stderr)
    compile()
    paths={}
    for n in names:
        code=(src/n).read_bytes();public=(a.caller/'Source'/n).read_bytes()
        if code!=public:raise ValueError('Provider input source differs from public checkout: '+n)
        paths[n]=digest(src/n)
    original=where/'published';shutil.copytree(exe.parent,original)
    if route=='panel':
        change(src/'FitWork59.cs','Outfit.Shape,Outfit.OrderedDefs,','Outfit.Shape,')
        change(src/'FitWork59.cs','writer.Write(Receipt?.Signature??"");','')
    else:
        change(src/'AutomaticClothingFit59.cs','+key+"/"+sheetReceipt?.Slot.Id+"/"+sheetReceipt?.Signature','+key')
    compile()
    return original/exe.name,exe,paths


def invoke(a,exe,install,save,case,old,raw):
    save.mkdir(parents=True);install.mkdir(exist_ok=True,parents=True)
    proc=subprocess.run([a.dotnet,exe,install,save,case,raw,old],capture_output=True,text=True)
    if proc.returncode:raise RuntimeError(proc.stdout+proc.stderr)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def experiment(a,tmp,exe,route):
    tmp.mkdir()
    seed=tmp/'base'
    orig=invoke(a,exe,seed/'install',seed/'save','same','',seed/'geometry.bin')
    expected=(seed/'geometry.bin').read_bytes()
    results={}
    for case in ('same','outer','signature','slot'):
        root=tmp/case;install=root/'install';cache=install/'ClothingFitCache59';cache.mkdir(parents=True)
        snapshot(seed/'install/ClothingFitCache59/fits.sqlite3',cache)
        probes=[]
        for passno in (1,2):
            raw=root/f'{passno}.bin'
            row=invoke(a,exe,install,root/f'save-{passno}',case,orig['key'],raw)
            row['positionsAndNormalsBitEqual']=raw.read_bytes()==expected
            row['sameFullKey']=row['key']==orig['key']
            row['sameSlot']=row['slot']==orig['slot']
            probes.append(row)
        results[case]=probes
    return dict(binary=digest(exe),seed=orig,cases=results)


def validate(report,route):
    seed=report['seed']
    if seed['origin']!='solve' or seed['writes']!=1 or not seed['sourceChanged']:
        raise ValueError('Seed did not solve and publish nonidentity geometry')
    for case,(initial,reopen) in report['cases'].items():
        for r in (initial,reopen):
            if not r['positionsAndNormalsBitEqual'] or not r['wrongMiss'] or r['sourceHash']!=seed['sourceHash']:
                raise ValueError('Changed geometry or unguarded wrong key: '+case)
        if not initial['oldAtOldSlot'] or initial['oldAtNewSlot']!=(case in ('same','signature')):
            raise ValueError('Initial address isolation failure: '+case)
        expectedKey=case=='same' or (route=='panel' and case=='slot')
        if initial['sameFullKey']!=expectedKey or initial['sameSlot']!=(case in ('same','signature')):
            raise ValueError('Public key or address failed to discriminate '+case)
        hit=case=='same'
        if (initial['origin'],initial['writes'])!=(('disk',0) if hit else ('solve',1)):
            raise ValueError('Incorrect first provider hit/write: '+case)
        if reopen['origin']!='disk' or reopen['writes'] or reopen['key']!=initial['key']:
            raise ValueError('First cross-save needs a write or wrong geometry: '+case)
        if case=='signature' and reopen['oldAtOldSlot']:raise ValueError('Replaced signature still hit')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('core','caller','work','output'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet');a=p.parse_args()
    a.work=a.work.resolve();a.work.mkdir(parents=True,exist_ok=True);a.core=a.core.resolve();a.caller=a.caller.resolve()
    a.output.parent.mkdir(parents=True,exist_ok=True);a.source_hashes={}
    report={}
    for route in ('panel','sheet'):
        original,mutant,sources=compile_pair(a,a.work/route,route)
        result=experiment(a,a.work/(route+'-positive'),original,route)
        validate(result,route)
        fault=experiment(a,a.work/(route+'-negative'),mutant,route)
        try:validate(fault,route)
        except ValueError as err:failure=str(err)
        else:raise AssertionError('Removing key inputs escaped the production-key guard')
        if fault['cases']['signature'][0]['origin']!='disk' or not fault['cases']['signature'][0]['sameFullKey']:
            raise AssertionError('Same-slot signature fault did not cause a real stale provider hit')
        report[route]=dict(sourceHashes=sources,production=result,mutant=fault,mutantRejected=failure)
        a.output.write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
