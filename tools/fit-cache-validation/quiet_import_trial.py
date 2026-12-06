"""Try a bounded, cancellable worker-only admission delay against the current scheduling policy."""
import argparse
import json
from pathlib import Path
import shutil

import contour_migration
import foreground_tail
import identity
from provider_ab import change


def prepare(a):
    original=json.loads((a.cohorts/"catalogs.json").read_text())
    seed=original[a.schema]
    src=Path(seed["runner"]).parents[3]
    dest=a.work/"bounded"
    shutil.copytree(src,dest,ignore=shutil.ignore_patterns("bin","obj"))
    store=dest/"FitStore.Legacy.cs"
    change(dest/"FitStore.Writer.cs","readonly object gate=new();",
           "internal bool HasPendingWrites => Volatile.Read(ref count)!=0;\n    readonly object gate=new();")
    change(store,"    async Task RunMigration(){",'''    // Only the worker yields. Do not hold the V1 file mutex, an open SQL
    // transaction, or the writer queue monitor while waiting for live activity.
    async Task YieldToLiveWork(CancellationToken token) {
        long now = Environment.TickCount64;
        long deadline = now + 32;
        while (now - Volatile.Read(ref lastLiveRead) < 16 || Writer.HasPendingWrites) {
            await Task.Delay(8, token).ConfigureAwait(false);
            now = Environment.TickCount64;
            if (now >= deadline) return;
        }
        await Task.Yield();
    }

    async Task RunMigration(){''')
    change(store, "await Task.Delay(16,active.Token).ConfigureAwait(false);",
           "await Task.Delay(16,active.Token).ConfigureAwait(false);\n                await YieldToLiveWork(active.Token).ConfigureAwait(false);")
    change(store,'''if(Environment.TickCount64-Volatile.Read(ref lastLiveRead)<16||Writer.Snapshot().PendingCount!=0)
                        await Task.Delay(8,active.Token).ConfigureAwait(false);
                    else await Task.Yield();''',"await YieldToLiveWork(active.Token).ConfigureAwait(false);")
    identity.compile_project(a.dotnet,dest/"Runner.csproj")
    exe=next((dest/"bin/Release").glob("net*/Runner.dll"))
    binaries={arm:dict(seed,runner=str(runner),runnerSha=foreground_tail.hashfile(runner))
              for arm,runner in (("published-schedule",Path(seed["runner"])),("bounded-worker",exe))}
    (a.work/"binaries.json").write_text(json.dumps(binaries))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("build","work","cohorts","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--prepare",action="store_true")
    p.add_argument("--schema",choices=("V4","V5"),default="V5")
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--dotnet",default="dotnet")
    a=p.parse_args()
    a.work=a.work.resolve();a.build=a.build.resolve()
    a.work.mkdir(parents=True,exist_ok=True)
    a.rows,a.vertices,a.period_ms,a.burst,a.archive_rows,a.archive_vertices=96,256,8,4,256,1024
    if a.prepare:
        prepare(a)
        return
    binaries=json.loads((a.work/"binaries.json").read_text())
    seed=json.loads((a.cohorts/"catalogs.json").read_text())[a.schema]
    runs=[]
    for trial in range(1,a.repeats+1):
        for order,arms in (("AB",tuple(binaries)),("BA",tuple(reversed(binaries)))):
            for arm in arms:
                executable={k:binaries[arm][k] for k in ("runner","runnerSha")}
                r=contour_migration.measured(a,arm,dict(seed,**executable),record_history_changes=True)
                r.update(order=order,trial=trial);runs.append(r)
                a.output.write_text(json.dumps(dict(
                    pair="bounded-"+a.schema,seed=seed["seedSha"],programs={s:b["runnerSha"] for s,b in binaries.items()},
                    cases=runs),separators=(",",":")))
                print(trial,order,arm,r["hits"],r["solved"],flush=True)


if __name__=="__main__":
    main()
