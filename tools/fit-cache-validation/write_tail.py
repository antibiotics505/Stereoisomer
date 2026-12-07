"""Measure publication offers, worker COMMIT and fresh-process readback on one selected volume."""
import argparse
import json
import os
import sys
from pathlib import Path
import platform
import shutil
import subprocess
sys.dont_write_bytecode=True
from native_pilot import digest, summarize, volume


def observe(program, kit, root, label, order, action, install, dest, run_id, existing=0, rejection=None):
    cmd = [program, kit/"Runner.dll",action,install,kit/"cases",label,run_id,order,str(existing)]
    env=dict(os.environ, TMP=str(root/"runtime-tmp"), TEMP=str(root/"runtime-tmp"),
             DOTNET_CLI_HOME=str(root/"runtime-tmp"), DOTNET_CLI_TELEMETRY_OPTOUT="1",
             DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1", DOTNET_NOLOGO="1",
             DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1")
    p=subprocess.run(cmd,capture_output=True,text=True,timeout=90,env=env)
    if rejection:
        if p.returncode==0 or rejection not in p.stderr:
            raise RuntimeError("Control failed to reject at expected site: "+action+" "+p.stderr[-400:])
        result={"rejected":True,"mode":action,"reason":rejection}
    else:
        if p.returncode:
            raise RuntimeError(action+" failed: "+p.stderr[-1800:])
        result=json.loads(p.stdout.strip().splitlines()[-1])
    dest.write_text(json.dumps(result,indent=2)+"\n")
    return result


def distribution(writes):
    timing = {"foregroundOffer":["issueTick","returnTick"],"workerStartFromIssue":["issueTick","workerStartTick"],
              "workerToCommit":["workerStartTick","commitReturnTick"],"sqliteCommitCall":["commitEnterTick","commitReturnTick"],
              "issueToCommitted":["issueTick","commitReturnTick"],"issueToWriterCompletion":["issueTick","completionTick"]}
    stats={}
    for name,(left,right) in timing.items():
        values=[(row[right]-row[left])*1000/run["stopwatchFrequency"] for run in writes for row in run["samples"]]
        stats[name]=summarize(values)
    return stats


def volume_guid(path):
    import ctypes
    api=ctypes.WinDLL("kernel32",use_last_error=True)
    mount=ctypes.create_unicode_buffer(32768)
    name=ctypes.create_unicode_buffer(64)
    while not path.exists():
        if path.parent==path:raise ValueError("Volume does not exist")
        path=path.parent
    if not api.GetVolumePathNameW(str(path),mount,len(mount)) or not api.GetVolumeNameForVolumeMountPointW(mount.value,name,len(name)):
        raise ctypes.WinError(ctypes.get_last_error())
    return name.value.casefold()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--platform",choices=("windows","linux"),default="windows")
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--rounds",type=int,default=2)
    p.add_argument("--dotnet",default="dotnet")
    args=p.parse_args()
    if platform.system().lower()!=args.platform or platform.machine().lower() not in ("amd64","x86_64"):
        p.error("Select the actual x64 platform")
    if args.rounds<2 or args.rounds%2:
        p.error("Use an even number of rounds for paired order")
    kit=Path(__file__).resolve().parent
    root=args.work.resolve()
    if args.platform=="windows":
        system=Path("C:/")
        if not root.drive or not kit.drive or root.drive.upper()=="C:" or kit.drive.upper()=="C:" or (
                system.exists() and volume_guid(system) in (volume_guid(root),volume_guid(kit))):
            p.error("Extract and run this pilot on a non-C NTFS volume")
    proof=json.loads((kit/"write-kit.json").read_text())
    for name,sha in proof["files"].items():
        if digest(kit/name)!=sha:raise ValueError("Kit file hash differs: "+name)
    root.mkdir(parents=True,exist_ok=False)
    (root/"runtime-tmp").mkdir()
    fs=volume(root) if args.platform=="windows" else "Linux local filesystem"
    if args.platform=="windows" and fs.upper()!="NTFS":
        p.error("Select an NTFS work directory")
    by_arm={"empty":[]}
    layouts=proof["seedLayouts"]
    for layout in layouts:by_arm[str(layout["page"])]=[]
    for n in range(args.rounds):
        order=("forward","reverse")[n%2]
        launch=layouts if n%2==0 else list(reversed(layouts))
        for layout in [None, *launch]:
            arm="empty" if layout is None else str(layout["page"])
            existing=0 if layout is None else layout["rows"]
            folder=root/str(n)/arm
            install=folder/"install"
            install.mkdir(parents=True)
            if layout is not None:
                data=install/"ClothingFitCache59";data.mkdir()
                shutil.copyfile(kit/layout["file"],data/"fits.sqlite3")
            run_id=f"independent-{n}-{arm}"
            def call(mode,reject=None):
                return observe(args.dotnet,kit,root,args.platform,order,mode,install,folder/(mode+".json"),run_id,
                               existing=existing,rejection=reject)
            row=call("write");duplicate=call("repeat");reopened=call("reopen")
            if row["db"]["rows"]!=existing+64 or row["db"]["uniqueKeys"]!=existing+64 or row["commits"]!=64 or duplicate["commits"]!=0 or reopened["exact"]!=64:
                raise ValueError("Low-reuse write, repeat or reopen failed")
            if layout and (row["db"]["pageSize"]!=layout["page"] or row["db"]["schema"]!=layout["schema"]):
                raise ValueError("Wrong physical layout")
            if n==0 and layout is None:call("bad-history","Ordered history differs from witness")
            by_arm[arm].append(row)
            # This directory was created above from a verified seed into a previously absent output root.
            # Release each private measurement copy after its new-process durability/geometry/history checks.
            shutil.rmtree(install)
    folder=root/"controls";folder.mkdir()
    for mode in ("held","reopen-held","drop-marker"):
        install=folder/("fault" if mode=="drop-marker" else "held-install")
        install.mkdir(exist_ok=True)
        observe(args.dotnet,kit,root,args.platform,"forward",mode,install,folder/(mode+".json"),"controls",
                rejection="Missing or invalid successful COMMIT markers" if mode=="drop-marker" else None)
    report=dict(platform=args.platform,volume=fs,runnerSha256=proof["files"]["Runner.dll"],rounds=args.rounds,
        solvedCasesPerRound=64,uniqueKeysPerArm=64,firstPixelObserved=False,
        arms={arm:dict(writeMilliseconds=distribution(runs),freshCommits=sum(r["commits"] for r in runs),
                  firstIssued=[r["samples"][0] for r in runs],peakQueue=max(r["queue"]["PeakCount"] for r in runs),
                  peakRSS=max(r["peakRss"] for r in runs)) for arm,runs in by_arm.items()},
        firstPixelTick=None, observedFirstPixelCount=0, pixelObservation="Portable headless storage process has no game view.",
        commitMeaning="Successful return from publisher SQLite COMMIT; writer requests synchronous FULL; separate process verifies every row.",
        scope="Fixture replays actual solver output. Prepared data and opening the managed store are outside offer timing. Bursts of eight with coordinator drain between bursts. Each arm uses a new installation; seeded arms use identical disjoint rows and alternate launch order.")
    (root/"summary.json").write_text(json.dumps(report,indent=2)+"\n")
    print(root/"summary.json")


if __name__=="__main__":main()
