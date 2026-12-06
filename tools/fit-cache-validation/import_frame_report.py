"""Summarize named per-frame GC, JIT, runnable delay, archive/owner wait and durable outcomes."""
import argparse
import json
import math
from pathlib import Path


def percentiles(values):
    xs = sorted(values)
    if not xs:
        return {}
    return {name: round(xs[math.ceil(q*len(xs))-1], 4)
            for name, q in (("p50", .50), ("p95", .95), ("p99", .99), ("max", 1))}


def overlap(begin, end, other_begin, other_end):
    return max(0, min(end, other_end) - max(begin, other_begin))


def frame(row, i):
    study = row["study"]
    b,e,cpu,rq,jit,pjit,gc,*gens = study["frames"][i]
    protocol = study.get("intervention",{})
    waits = [
        [event["site"], overlap(b,e,event["b"],event["e"])]
        for event in study.get("waits",{}).get("events",[]) if event["role"] == "owner"
        and overlap(b,e,event["b"],event["e"])
    ]
    stages = [
        [stage["stage"], overlap(b,e,stage["b"],stage["e"])] for stage in protocol.get("ownerStages",[])
        if overlap(b,e,stage["b"],stage["e"])
    ]
    samples = [s["state"] + "/" + s["channel"] for s in study.get("waits",{}).get("samples",[]) if b <= s["t"] < e]
    return dict(arm=row["arm"],trial=row["trial"],order=row["order"],update=i,wall=row["owner"][i],
                ownerCpu=cpu,runqueue=rq,ownerJit=jit,allJit=pjit,processGC=gc,collections=gens,
                archiveOverlap=row["overlap"][i],ownerWaits=waits,ownerStages=sorted(stages,key=lambda t:-t[1])[:6],
                ownerStates={kind:samples.count(kind) for kind in sorted(set(samples))},
                pinnedControl=overlap(b,e,protocol.get("interruptBegin") or 0,protocol.get("interruptEnd") or 0),
                parkedTransaction=overlap(b,e,protocol.get("holdBegin") or 0,protocol.get("holdEnd") or 0))


def summarize(rows):
    frames = [cost for r in rows for cost in r["owner"]]
    worst_rows = [frame(r, max(range(len(r["owner"])),key=r["owner"].__getitem__)) for r in rows]
    target = 0 if rows[0]["arm"] in ("held-transaction","coupled-owner") else 3
    metrics = dict(
        processes=len(rows),activeUpdates=len(frames),owner=percentiles(frames),
        order={o:percentiles([v for r in rows if r["order"]==o for v in r["owner"]]) for o in ("AB","BA")},
        actualArchiveOverlap=sum(r["actualOverlap"] for r in rows),firstReopen=sum(r["exactReopen"] for r in rows),
        queuePeak=max(r["q"]["PeakCount"] for r in rows),allQueuesDrained=all(not r["q"]["PendingCount"] for r in rows),
        first=percentiles(r["first"] for r in rows),lastVisible=percentiles(r["allReady"] for r in rows),
        liveWriteDrain=percentiles(r["drained"] for r in rows),
        archiveDone=percentiles(r["study"]["intervention"]["archiveDone"] for r in rows if r["study"].get("intervention")),
        lastBatchEnd=percentiles(max(s[1] for s in r["study"]["archiveSegments"]) for r in rows if r["study"]["archiveSegments"]),
        rssMiB=max(r["rss"] for r in rows)/1048576,
        worstPerTrial=worst_rows,worst=max(worst_rows,key=lambda v:v["wall"]),
        firstTwoUpdates=percentiles(v for r in rows for v in r["owner"][:2]),
        afterFirstTwo=percentiles(v for r in rows for v in r["owner"][2:]),
        targetFrames=[frame(r,target) for r in rows])
    page_ratio = lambda p:p["residentAfter"]/max(1,p["pages"])
    metrics["residentFraction"] = percentiles(page_ratio(r["pages"][-1]) for r in rows)
    metrics["activeStarts"] = percentiles(v for r in rows for v in r.get("frameIntervals",[]))
    metrics["rowChecks"] = dict(changed=sum(len(r.get("changedIncumbentHistories",[])) for r in rows),
        badMix=sum(not r["expectedMix"] for r in rows),badReopens=sum(not r["exactReopen"] for r in rows),
        archiveCounts=sorted({r["archive"] for r in rows}),historyCounts=sorted({r["rowHistories"] for r in rows}))
    if all("firstCrossProfile" in r for r in rows):
        cross=[r["firstCrossProfile"] for r in rows]
        metrics["firstCrossProfile"] = dict(owner=percentiles(v for c in cross for v in c["owner"]),
            ownerByOrder={o:percentiles(v for r in rows if r["order"]==o for v in r["firstCrossProfile"]["owner"]) for o in ("AB","BA")},
            first=percentiles(c["first"] for c in cross),residentFraction=percentiles(page_ratio(c["pages"][-1]) for c in cross),
            hits=sorted({c["hits"] for c in cross}),commits=sorted({c["commits"] for c in cross}),
            peakRSSMiB=max(c["rss"] for c in cross)/1048576)
    return metrics


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,nargs="+",required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    report={}
    for path in args.input:
        source=json.loads(path.read_text())
        rows=source["cases"]
        groups={arm:summarize([r for r in rows if r["arm"]==arm]) for arm in sorted({r["arm"] for r in rows})}
        if len(groups)>=2:
            arms=list(groups)
            matched={arm:[] for arm in arms}
            for order,trial in sorted({(r["order"],r["trial"]) for r in rows}):
                pair={r["arm"]:r for r in rows if r["order"]==order and r["trial"]==trial}
                if len(pair)!=len(arms):continue
                n=min(len(r["owner"]) for r in pair.values())
                for arm in arms:matched[arm].extend(pair[arm]["owner"][:n])
            for arm in arms:groups[arm]["matchedPrefix"]=dict(n=len(matched[arm]),owner=percentiles(matched[arm]))
        report[source["pair"]]=groups
    args.output.write_text(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
