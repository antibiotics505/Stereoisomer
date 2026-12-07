"""Attach inode-filtered synchronous POSIX call latency to each exact-key top point in a separate diagnostic."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from installed_verify import stopped_state
from template_points import residency
from point_read_tail import digest,pass_info

HERE=Path(__file__).resolve().parent


def change(file,old,new):
    body=file.read_text()
    if body.count(old)!=1:raise ValueError(old)
    file.write_text(body.replace(old,new))


def prepare(a):
    dest=a.work/'instrumented'
    shutil.copytree(a.probes/'diagnostic',dest,ignore=shutil.ignore_patterns('bin','obj'))
    shutil.copy2(HERE/'FileCallMeter.cs',dest)
    src=dest/'PointReadTail.cs'
    change(src,'const int Last=7;', 'const int Last=7;\n    static readonly HashSet<int> watch=(Environment.GetEnvironmentVariable("FIT_WATCH_INDICES")??"").Split((char)44,StringSplitOptions.RemoveEmptyEntries).Select(int.Parse).ToHashSet();')
    change(src,'||i==31;', '||i==31||watch.Contains(i);')
    change(src,'if(kept.Count>18){','if(kept.Count>18+watch.Count){')
    change(src,'w.Index!=31).MinBy','w.Index!=31&&!watch.Contains(w.Index)).MinBy')
    change(src,'record struct Meter(long Tick,','record struct Meter(FileCallMeter Io,long Tick,')
    change(src,'return new(Stopwatch.GetTimestamp(),','return new(FileCallMeter.Now(),Stopwatch.GetTimestamp(),')
    change(src,'blockReadBytes=Reads-before.Reads,','native=Io.Since(before.Io),blockReadBytes=Reads-before.Reads,')
    subprocess.run(['cc','-shared','-fPIC','-Wall','-Wextra','-Werror','-O2','-o',a.work/'libfitfilecalls.so',HERE/'PointFileCalls.c','-ldl'],check=True)
    subprocess.run([a.dotnet,'build',dest/'Runner.csproj','-c','Release','-v','quiet','-p:UseSharedCompilation=false'],check=True)


def filter_control(a,dll,lib):
    sample=a.probes/'prime.json'
    target=a.v4.resolve()
    other=a.v5.resolve()
    if target.samefile(other):raise ValueError('Control requires a distinct inode')
    results=[]
    for label,watched in [('matching',target),('other',other)]:
        env=dict(os.environ,LD_PRELOAD=str(lib),LD_LIBRARY_PATH=str(a.work),FIT_FILE_CALLS_TARGET=str(watched))
        row=json.loads(subprocess.check_output([a.dotnet,dll,target.parent,sample,'diagnostic','none'],env=env,text=True).splitlines()[-1])
        counts=[v['total']['native']['preadCalls'] for v in row['first']['slow']]
        if (sum(counts)>0)!=(label=='matching'):raise ValueError('Native probe selected the wrong file')
        results.append(dict(arm=label,readCounts=counts,verifiedPoints=len(row['first']['ticks'])))
    a.output.write_text(json.dumps(results,indent=2)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('work','probes','v4','v5','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet')
    p.add_argument('--prepare',action='store_true')
    p.add_argument('--filter-control',action='store_true',help='Use two small equivalent stores with prime.json to validate inode selection')
    p.add_argument('--trials',type=int,default=2)
    p.add_argument('--watch',nargs='*',type=int,default=[],help='Always retain each specified zero-based target')
    a=p.parse_args();a.work=a.work.resolve();a.work.mkdir(parents=True,exist_ok=True)
    if a.prepare:prepare(a);return
    dll=next((a.work/'instrumented/bin/Release').glob('net*/Runner.dll'))
    lib=a.work/'libfitfilecalls.so';manifest=a.probes/'targets.json'
    if a.filter_control:filter_control(a,dll,lib);return
    out=dict(binary=digest(dll),shim=digest(lib),targets=digest(manifest),watched=a.watch,runs=[])
    for t in range(a.trials):
        for order,pair in [('AB',('v4','v5')),('BA',('v5','v4'))]:
            for arm in pair:
                db=getattr(a,arm).resolve();before=stopped_state(db)
                env=dict(os.environ,LD_PRELOAD=str(lib),LD_LIBRARY_PATH=str(a.work),FIT_FILE_CALLS_TARGET=str(db),FIT_WATCH_INDICES=','.join(map(str,a.watch)))
                with db.open('rb') as f:
                    os.posix_fadvise(f.fileno(),0,0,os.POSIX_FADV_DONTNEED)
                    cold=residency(f)
                    row=json.loads(subprocess.check_output([a.dotnet,dll,db.parent,manifest,'diagnostic','none'],env=env,text=True).splitlines()[-1])
                    warm=residency(f)
                if stopped_state(db)[0]!=before[0]:raise ValueError('Source changed')
                if not any(v['total']['native']['preadCalls']>0 for v in row['first']['slow']):
                    raise ValueError('Interposed pread did not see any reads of the designated inode')
                row.update(arm=arm,order=order,trial=t+1,residentBefore=cold,residentAfter=warm)
                out['runs'].append(row);a.output.write_text(json.dumps(out,separators=(',',':'))+'\n')
                print(arm,order,t+1,pass_info(row['first']),flush=True)


if __name__=='__main__':main()
