"""Read the same exact rows in original and circularly shifted order and watch GC at the same key/ordinals."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
from point_native_calls import change
from point_read_tail import digest
from template_points import residency,stopped_state


def prepare(a):
    root=a.work/'watch'
    shutil.copytree(a.probes/'normal',root,ignore=shutil.ignore_patterns('bin','obj'))
    src=root/'PointReadTail.cs'
    change(src,'long t=Stopwatch.GetTimestamp();','''bool watch=i==watchOrdinal||i==watchKey;
            var p0=watch?GC.GetTotalPauseDuration():default;
            int g0=watch?GC.CollectionCount(0):0;
            long jit=watch?JitInfo.GetCompilationTime(true).Ticks:0;
            long t=Stopwatch.GetTimestamp();''')
    change(src,'ticks[i]=dt;','''ticks[i]=dt;
            if(watch)witness.Add(new {i,row.Slot,wallMs=1000d*dt/Stopwatch.Frequency,
                gcMs=(GC.GetTotalPauseDuration()-p0).TotalMilliseconds,collections=GC.CollectionCount(0)-g0,
                jitMs=(JitInfo.GetCompilationTime(true).Ticks-jit)/10000d});''')
    change(src,'long start=Stopwatch.GetTimestamp();','''int watchOrdinal=int.Parse(Environment.GetEnvironmentVariable("FIT_WATCH_ORDINAL")!);
        int watchKey=int.Parse(Environment.GetEnvironmentVariable("FIT_WATCH_KEY")!);
        var witness=new List<object>();long start=Stopwatch.GetTimestamp();''')
    change(src,'return new {tickFrequency=','return new {witness,tickFrequency=')
    subprocess.run([a.dotnet,'build',root/'Runner.csproj','-c','Release','-v','quiet','-p:UseSharedCompilation=false'],check=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('probes','work','v4','v5','output'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet');p.add_argument('--index',type=int,required=True)
    p.add_argument('--shift',type=int,required=True);p.add_argument('--trials',type=int,default=1)
    p.add_argument('--prepare',action='store_true');a=p.parse_args()
    a.work.mkdir(parents=True,exist_ok=True)
    if a.prepare:prepare(a);return
    exe=next((a.work/'watch/bin/Release').glob('net*/Runner.dll'))
    targets=a.probes/'targets.json';source=json.loads(targets.read_text());shift=a.shift%len(source)
    shifted=a.work/'shifted.json';shifted.write_text(json.dumps(source[shift:]+source[:shift]))
    if not 0<=a.index<len(source) or not shift:raise ValueError('Need a valid index and a nonzero ordinal shift')
    out=dict(index=a.index,shift=shift,slot=source[a.index]['Slot'],inputSha=digest(targets),runner=digest(exe),runs=[])
    plan=[('v4',0),('v5',0),('v4',shift),('v5',shift)]
    for trial in range(1,a.trials+1):
        for order,sequence in [('AB',plan),('BA',reversed(plan))]:
            for arm,offset in sequence:
                path=getattr(a,arm).resolve();state=stopped_state(path)
                tracked=(a.index-offset)%len(source)
                with path.open('rb') as f:
                    os.posix_fadvise(f.fileno(),0,0,os.POSIX_FADV_DONTNEED);pages=residency(f)
                    env=dict(os.environ,FIT_WATCH_ORDINAL=str(a.index),FIT_WATCH_KEY=str(tracked))
                    row=json.loads(subprocess.check_output([a.dotnet,exe,path.parent,shifted if offset else targets,'normal','none'],
                        env=env,text=True).splitlines()[-1])
                if state[0]!=stopped_state(path)[0] or pages['resident']:raise ValueError('Database changed or pages resident')
                if not any(x['i']==tracked and x['Slot']==out['slot'] for x in row['first']['witness']):raise ValueError('Intended key was not observed')
                out['runs'].append(dict(arm=arm,shift=offset,trial=trial,order=order,resident=pages,**row))
                a.output.write_text(json.dumps(out,separators=(',',':'))+'\n')
                print(arm,offset,order,row['first']['witness'],flush=True)


if __name__=='__main__':main()
