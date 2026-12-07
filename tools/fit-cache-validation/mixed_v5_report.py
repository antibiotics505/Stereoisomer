"""Summarize interleaved V5 point observations; comparisons are template minus inline within a pair."""
import argparse
from collections import defaultdict
import json
from math import ceil
from pathlib import Path


def quant(samples):
    values = sorted(samples)
    return {key: round(values[ceil(q*len(values))-1], 6)
            for key,q in (("p50",.5), ("p95",.95), ("p99",.99), ("max",1))}


def summarize(raw, pairs):
    groups = defaultdict(list)
    per_run = []
    phase_samples = defaultdict(list)
    resource_totals = defaultdict(int)
    top = defaultdict(list)
    floors = []
    for r in raw["runs"]:
        f = r["tickFrequency"]
        floors.extend(t*1000/f for t in r["consecutiveMarkerTicks"])
        kinds = [kind for _,kind in r["sequence"]]
        if r["residentBefore"]["resident"] != 0:
            raise ValueError("Cold start page precondition failed")
        for name in ("first", "warm"):
            route = r[name]
            times = [ticks*1000/f for ticks in route["ticks"]]
            detail = {"trial":r["trial"], "order":r["order"], "pass":name,
                      "firstPair":[{"pair":idx,"kind":kind,"ms":times[i]} for i,(idx,kind) in enumerate(r["sequence"][:2])]}
            for kind in ("inline","template"):
                detail[kind] = quant(t for t,k in zip(times,kinds) if k==kind)
            per_run.append(detail)
            for i,(pair_id,kind) in enumerate(r["sequence"]):
                prefix = f"{name}/{kind}/"
                t = times[i]
                basis = "basis" if pairs[pair_id][kind]["Basis"] else "noBasis"
                for cat in ("all","firstInPair" if i%2==0 else "secondInPair",basis,r["order"]):
                    groups[prefix+cat].append(t)
                if i >= 2:
                    groups[prefix+"exceptFirstPair"].append(t)
                if i==0:
                    groups[prefix+"processPassFirst"].append(t)
                parts = route["parts"][i] if route["parts"] else []
                for phase,values in zip(r["stages"],parts):
                    phase_samples[prefix+phase].append(values[0]*1000/f)
                    for counter,value in zip(r["counters"][1:], values[1:]):
                        resource_totals[f"{prefix}{phase}/{counter}"] += value
                top[name+"/"+kind].append((t,pair_id,i,r["trial"],r["order"],parts))
            for i in range(0,len(times),2):
                left, right = r["sequence"][i:i+2]
                if left[0] != right[0] or left[1]==right[1]:
                    raise ValueError("Not an inline/template pair")
                group = f"{name}/pairedDelta/"
                delta = times[i+1]-times[i] if right[1]=="template" else times[i]-times[i+1]
                for cat in ("all", "templateFirst" if left[1]=="template" else "inlineFirst",
                            "basis" if pairs[left[0]]["inline"]["Basis"] else "noBasis"):
                    groups[group+cat].append(delta)
    peaks = {}
    for key, rows in top.items():
        peaks[key] = [{"ms":t,"pair":p,"index":i,"trial":n,"order":o,
                       "stages":dict(zip(raw["runs"][0]["stages"],parts))}
                      for t,p,i,n,o,parts in sorted(rows, key=lambda v:-v[0])[:3]]
    return {"mode":raw["mode"], "fileSha":raw["fileSha"], "pairsSha":raw["pairsSha"],
            "counters":raw["runs"][0]["counters"],"frequency":raw["runs"][0]["tickFrequency"],
            "clockFloorMs":quant(floors) if floors else None,
            "milliseconds":{k:{"n":len(v),**quant(v)} for k,v in sorted(groups.items())},
            "phaseMs":{k:quant(v) for k,v in sorted(phase_samples.items())},
            "resourceSums":dict(resource_totals), "perRun":per_run,"slowest":peaks}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pairs", type=Path, required=True)
    p.add_argument("--raw", type=Path, required=True, nargs="+")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    pairs = json.loads(a.pairs.read_text())
    from point_read_tail import digest
    file_sha = digest(a.pairs)
    reports = {}
    for path in a.raw:
        raw = json.loads(path.read_text())
        if raw["pairsSha"] != file_sha:
            raise ValueError("Fixture oracle differs from measured pairs")
        if raw["mode"] in reports:
            raise ValueError("Duplicate measurement mode")
        reports[raw["mode"]] = summarize(raw,pairs)
    a.output.write_text(json.dumps(reports, indent=2)+"\n")


if __name__=="__main__":
    main()
