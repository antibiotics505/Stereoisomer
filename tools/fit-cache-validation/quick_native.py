"""Run the official UAT file provider and one candidate binary on V4/V5, using the same 96 witnesses."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from native_pilot import allocated, digest, summarize, volume


def footprint(root):
    return sum(allocated(p) for p in root.rglob("*") if p.is_file())


def metrics(rows):
    samples=defaultdict(list)
    for row in rows:
        for key in ("firstMs","crossMs","read","repeat","scan","write","duplicate","writerSetup",
                    "allocatedBytes","cpuMs","peakWorkingSet"):
            value=row[key]
            samples[key].extend(value if isinstance(value,list) else [value])
    return {key:summarize(values) for key,values in samples.items()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit",type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument("--work",type=Path,required=True)
    parser.add_argument("--platform",choices=("windows","linux"),default="windows")
    parser.add_argument("--rounds",type=int,default=2)
    parser.add_argument("--dotnet",default="dotnet")
    args=parser.parse_args()
    if (args.platform=="windows") != (os.name=="nt") or (args.platform=="linux" and not sys.platform.startswith("linux")):
        parser.error("Requested platform does not match native OS")
    if args.rounds<2 or args.rounds%2:
        parser.error("Use an even number of paired rounds")
    kit=args.kit.resolve();work=args.work.resolve()
    index=json.loads((kit/"quick-kit.json").read_text())
    for name,expected in index["files"].items():
        if digest(kit/name)!=expected:raise ValueError("Kit hash mismatch: "+name)
    work.mkdir(exist_ok=False,parents=True)
    fs=volume(work)
    if os.name=="nt" and fs.upper()!="NTFS":raise ValueError("An NTFS work directory is required")
    cohorts={s["slot"]:s["cohort"] for s in json.loads((kit/"cases/cases.json").read_text())}
    results=[]
    for i in range(args.rounds):
        arms=["UAT","V4","V5"] if i%2==0 else ["V5","V4","UAT"]
        for arm in arms:
            # Repeat exactly the same seed for the forward and reverse order in a pair.
            seed=947+i//2
            folder=work/(str(i)+"-"+arm);install=folder/"install"
            shutil.copytree(kit/"seeds"/arm,install)
            before=footprint(install)
            tool=kit/index["arms"][arm]/"Runner.dll"
            out=subprocess.run([args.dotnet,tool,"measure",install,kit/"cases",args.platform,str(seed)],
                               capture_output=True,text=True)
            if out.returncode:raise RuntimeError(arm+" failed: "+out.stdout+out.stderr)
            row=json.loads(out.stdout.strip().splitlines()[-1])
            if (row["schema"]!=index["schemas"][arm] or row["cases"]!=96 or row["added"]!=24 or
                row["wrongKeys"]!=24 or row["reopenedReceipts"]!=120 or (arm=="V5" and row["linked"]<index["linked"])):
                raise ValueError("Unexpected backend, missing template hits, or incomplete correctness gate")
            if len(row["order"])!=96 or set(row["order"])!=set(cohorts):
                raise ValueError("Address stream differs from common fixtures")
            row.update(arm=arm,round=i,seed=seed,allocatedBefore=before,allocatedAfter=footprint(install))
            (folder/"raw.json").write_text(json.dumps(row,indent=2))
            shutil.rmtree(install)
            results.append(row)
    by={}
    for arm in ("UAT","V4","V5"):
        matches=[x for x in results if x["arm"]==arm]
        by[arm]={"all":metrics(matches),"forward":metrics(matches[::2]),"reverse":metrics(matches[1::2]),
                 "allocatedBefore":matches[0]["allocatedBefore"],"native":matches[0]["native"]}
        by[arm]["byCohort"]={}
        for cohort in ("expanded","independent"):
            by[arm]["byCohort"][cohort]={stage:summarize(
                [value for row in matches for slot,value in zip(row["order"],row[stage],strict=True)
                 if cohorts[slot]==cohort]) for stage in ("read","repeat")}
    increases=[]
    for order in ("forward","reverse"):
        for stage in ("read","repeat"):
            for q in ("p95","p99","max"):
                if by["V5"][order][stage][q]>by["V4"][order][stage][q]:
                    increases.append([order,stage,q,by["V4"][order][stage][q],by["V5"][order][stage][q]])
    summary=dict(platform=args.platform,volume=fs,rounds=args.rounds,correctness=True,arms=by,
        pairedCandidateRunnerSHA256=digest(kit/"candidate/Runner.dll"),observedV5PointIncreases=increases,
        pageCache="uncontrolled after private seed copies",gameFirstPixel=None,
        clock="managed worker provider wall milliseconds; process startup and seed copy excluded; firstMs includes first construction and read")
    (work/"summary.json").write_text(json.dumps(summary,indent=2))
    print(work/"summary.json")


if __name__=="__main__":
    main()
