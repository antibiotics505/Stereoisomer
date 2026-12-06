"""Hold a completed real solve across cancellation/session transitions, and independently remove cancellation."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import identity
import layer_lifetime
import provider_ab
import foreground_tail

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('runner','caller','work','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet');a=p.parse_args()
    a.work.mkdir(parents=True);source=a.runner.resolve().parents[3];cases=[]
    for mutant in (False,True):
        target=a.work/('removed' if mutant else 'production')
        shutil.copytree(source,target,ignore=shutil.ignore_patterns('obj','bin'))
        shutil.copy2(Path(__file__).with_name('HandoffCancel.cs'),target)
        change=provider_ab.change
        change(target/'FramePerf.cs','string control=Path.GetDirectoryName(install)!;',
            'if(mode.StartsWith("cancel-"))return RealHandoff(mode.Substring(7),store,verts);string control=Path.GetDirectoryName(install)!;')
        sheet=target/'SheetFitWork59.cs'
        change(sheet,'()=>ComputeSheet(input,disk,probe.Epoch,token),token,',
            '()=>{var result=ComputeSheet(input,disk,probe.Epoch,token);global::FramePerf.CompletedWorkerAnswer();return result;},token,')
        change(sheet,'internal static void PumpSheets(){','internal static int HandoffPending=>sheetActive.Count;\n internal static void PumpSheets(){')
        if mutant:change(sheet,'job.Stop.Cancel();job.Listeners.Clear();job.Source=null;','/* negative control: deliberately retain old completion and listener */')
        menu=(a.caller/'Source/ClothingWarmMenu59.cs').read_text()
        end=layer_lifetime.method(menu,'static void EndMenuWork()')
        host=target/'LayerLifetime.cs'
        change(host,'static void EndMenuWork(){menuStops++;}', '''static void PauseMaintenance(){}
    static CancellationTokenSource? clearCancellation;
    static void StopWarm(string reason){}
    sealed class DetachedWork{internal void SuspendAndCancel(){}}
    static DetachedWork? work;static readonly List<Action> callbacks=new();
    internal static void ChangeTestGame(){Current.Game=new Game();SyncGame();}
    '''+end)
        identity.compile_project(a.dotnet,target/'Runner.csproj')
        dll=target/'bin/Release'/a.runner.parent.name/a.runner.name
        for scenario in ('cancel','switch','absent'):
            with tempfile.TemporaryDirectory(dir=a.work) as td:
                d=Path(td);i=d/'install';s=d/'save';i.mkdir();s.mkdir()
                result=subprocess.run([a.dotnet,dll,'cancel-'+scenario,i,s,'3','256','8','4'],capture_output=True,text=True,timeout=30)
                if result.returncode:raise RuntimeError(str(result.stderr)+result.stdout[-500:])
                doc=json.loads(result.stdout.splitlines()[-1])
                if doc['passed']==mutant or mutant and doc['callbacksB']!=1:raise ValueError(str(doc))
                cases.append(dict(mutant=mutant,binary=foreground_tail.hashfile(dll),observation=doc))
    a.output.write_text(json.dumps(cases,indent=2)+'\n')

if __name__=='__main__':main()
