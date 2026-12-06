"""Fault a deferred duplicate probe, retain both outcomes and exercise the actual writer's cancellation/backoff."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import identity
from template_import_pair import install_final_store
from provider_ab import change


def run(args):
    reports={}
    for name,code in (("published",False),("retry",True)):
        project=args.work/name
        shutil.copytree(args.project,project,ignore=shutil.ignore_patterns("bin","obj"))
        shutil.copy2(Path(__file__).with_name("BusyReceiptHistory.cs"),project)
        change(project/"FramePerf.cs",'if(mode=="audit-records")', 'if(mode.StartsWith("busy-history-"))return BusyHistory(store,mode[13..]);\n        if(mode=="audit-records")')
        change(project/"FitCacheDatabaseV2.cs",'epoch = 0;\n        byte[] keyBytes = DecodeId(key), address = Address(slotId,keyBytes);',
               'epoch = 0;\n        global::FramePerf.BusyAtProbe(key,expected,worker.HasValue);\n        byte[] keyBytes = DecodeId(key), address = Address(slotId,keyBytes);')
        if code and args.caller:
            install_final_store(project,args.caller)
        elif code:
            raise ValueError("Supply a public checkout for the final producer")
        identity.compile_project(args.dotnet,project/"Runner.csproj")
        dll=next((project/"bin/Release").glob("net*/Runner.dll"))
        results=[]
        reports[name]=results
        for case in ("no-fault","same","changed","cancel","synchronous","sync-changed","sync-persistent","sync-cancel","force-sheet-update","persistent"):
            with tempfile.TemporaryDirectory(dir=args.work) as tmp:
                root=Path(tmp);install=root/"mod";save=root/"save";install.mkdir();save.mkdir()
                proc=subprocess.run([args.dotnet,str(dll),"busy-history-"+case,str(install),str(save),"1","256","8","4"],
                                    text=True,capture_output=True,timeout=35)
                if proc.returncode:raise RuntimeError(proc.stderr)
                row=json.loads(proc.stdout.strip().splitlines()[-1]);results.append(row)
                args.output.write_text(json.dumps(reports,indent=2))
    old={r["scenario"]:r for r in reports["published"]}
    fixed={r["scenario"]:r for r in reports["retry"]}
    for label,rows in (("published",old),("retry",fixed)):
        forced=rows["force-sheet-update"]
        if not all(forced[k] for k in ("result","suppliedExact","snapshotChanged","submittedHistory","geometryExact")) or forced["encodes"]!=1 or forced["publicationDelta"]!=1:
            raise ValueError("Application-requested same-wire refresh failed")
        for case,r in rows.items():
            if case=="force-sheet-update":continue
            if r["queue"]["PendingCount"] or not r["geometryExact"] or r["oldKeyHit"]:
                raise ValueError((label,case,"Queue, stale key or geometry gate"))
        if not rows["no-fault"]["oldPreserved"] or rows["no-fault"]["publicationDelta"]:
            raise ValueError("Natural duplicate re-dated an existing receipt")
        if not rows["changed"]["newStored"] or rows["changed"]["publicationDelta"]!=1 or rows["changed"]["oldKeyHit"]:
            raise ValueError("Genuine replacement failed")
        if rows["cancel"]["outcome"]!="Cancelled" or not rows["cancel"]["oldPreserved"] or not rows["cancel"]["recovered"]:
            raise ValueError("Cancelled write remained live")
    if old["same"]["oldPreserved"] or not old["same"]["newStored"] or old["same"]["publicationDelta"]!=1:
        raise ValueError("Old producer did not reproduce the duplicate history replacement")
    same=fixed["same"]
    if not same["oldPreserved"] or same["publicationDelta"] or same["queue"]["Retries"]!=1:
        raise ValueError("Deferred retry failed to protect the old per-outfit history")
    sync = fixed["synchronous"]
    if (sync["outcome"]!="True" or not sync["oldPreserved"] or sync["publicationDelta"] or sync["failures"]
            or old["synchronous"]["oldPreserved"] or old["synchronous"]["publicationDelta"]!=1):
        raise ValueError("Synchronous duplicate lost its valid snapshot")
    changed = fixed["sync-changed"]
    if changed["outcome"]!="True" or not changed["newStored"] or changed["publicationDelta"]!=1:
        raise ValueError("Synchronous genuine change did not publish")
    busy = fixed["sync-persistent"]
    if (busy["outcome"]!="False" or busy["observedDuplicateFaults"]!=2 or busy["failures"]!=1
            or not busy["oldPreserved"] or busy["publicationDelta"]):
        raise ValueError("Synchronous unreadable incumbent was re-dated or silently accepted")
    cancelled=fixed["sync-cancel"]
    if cancelled["outcome"]!="Cancelled" or not cancelled["oldPreserved"] or cancelled["publicationDelta"]:
        raise ValueError("Synchronous cancellation changed the store")
    if fixed["force-sheet-update"]["calls"]!=1:raise ValueError("External sheet validator was bypassed")
    for case in ("synchronous","sync-changed","sync-persistent","sync-cancel"):
        if fixed[case]["queue"]["Accepted"] or fixed[case]["queue"]["Retries"]:
            raise ValueError("Synchronous retry entered the deferred writer")
    permanent=fixed["persistent"]
    if (permanent["outcome"]!="Locked" or not permanent["oldPreserved"] or permanent["publicationDelta"]
            or permanent["firstRetry"]!="Locked" or not permanent["recovered"]
            or not 1<permanent["queue"]["Retries"]<100 or permanent["elapsedMs"]<10000):
        raise ValueError("Persistent busy failed the backoff, release or subsequent retry gate")
    return reports


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("project","work","output"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--caller",type=Path,required=True,help="Compile the candidate from its checkout under the two existing timing markers")
    p.add_argument("--dotnet",default="dotnet")
    a=p.parse_args();a.work.mkdir(parents=True);run(a)


if __name__=="__main__":main()
