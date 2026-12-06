"""Summarize matched migration trials without pooling dissimilar instrumentation or frame windows."""
import argparse
from collections import defaultdict
import csv
import json
import math
import math
from pathlib import Path
from statistics import median
import sys


def measurements(case):
    metrics = {}

    def add_window(name, summary):
        if summary and summary["n"]:
            for key in ("n", "p50", "p95", "p99", "max"):
                metrics[name + "." + key] = summary[key]

    add_window("activeFrameMs", case["activeFrameWorkMs"])
    add_window("frameIntervalMs", case["frameIntervalMs"])
    add_window("requestToAvailableMs", case["submitToAvailableMs"])
    add_window("requestToDurableMs", case["submitToDurableMs"])
    maintenance = case["maintenance"]
    if maintenance:
        add_window("migrationOverlapMs", maintenance["overlappedOwnerFramesMs"])
        metrics["migrationTotalMs"] = maintenance["totalExcludingGateMs"]
    light = case.get("light")
    if light and light["launchMs"] is not None:
        start,end = light["launchMs"],light["completedMs"]
        metrics["migrationTotalMs"] = end-start
        metrics["migrationStartOwnerMs"] = light["launchReturnedMs"]-start
        active = light["windows"][:case["activeFrames"]]
        costs = sorted(b-a for a,b in active if min(b,end)>max(a,start))
        if costs:
            add_window("migrationOverlapMs",dict(n=len(costs),**{
                name:costs[math.ceil(p*len(costs))-1]
                for name,p in (("p50",.5),("p95",.95),("p99",.99),("max",1.))}))
    light = case.get("light")
    if light and light["launchMs"] is not None:
        start, end = light["launchMs"], light["completedMs"]
        metrics["migrationStartOwnerMs"] = light["launchReturnedMs"] - start
        metrics["migrationTotalMs"] = end - start
        active = light["windows"][:case["activeFrames"]]
        overlaps = sorted(b-a for a,b in active if b>start and a<end)
        if overlaps:
            stats = {"n": len(overlaps)}
            for label, percentile in (("p50",.50),("p95",.95),("p99",.99),("max",1.0)):
                stats[label] = overlaps[math.ceil(percentile*len(overlaps))-1]
            add_window("migrationOverlapMs", stats)
    for name in ("pressure","diskPressure"):
        entry=case.get(name)
        if isinstance(entry,dict) and "fsyncs" in entry:
            metrics["peer.fsyncs"] = entry["fsyncs"]
    focus = case.get("focus")
    if focus:
        for name in ("fixedFirst24Ms", "first384msOwnerWork", "onWorkerSegmentFrameMs", "foregroundReadDuringMs"):
            add_window(name, focus[name])
        if not maintenance:
            add_window("migrationOverlapMs", focus["overlappedActiveFrameMs"])
        if focus["launchMs"] is not None:
            metrics["migrationStartOwnerMs"] = focus["launchReturnedMs"] - focus["launchMs"]
            metrics["migrationTotalMs"] = focus["asyncCompletedMs"] - focus["launchMs"]
        metrics["workerCpuMs"] = focus["workerThreadCpuMs"]
        metrics["workerRunqueueMs"] = focus["workerThreadRunqueueMs"]
        for name, value in focus["workerThreadIoDelta"].items():
            metrics["workerIo." + name] = value
        for label, stats in focus["backgroundScopes"].items():
            add_window("background." + label, stats)
        for name in ("firstFrame", "p95Frame", "absoluteWorstFrame"):
            for counter in ("cpuMs", "ownerJitMs", "gcPauseMs", "runqueueMs"):
                metrics[name + "." + counter] = focus[name]["counters"][counter]
    for name in ("firstReadyMs", "firstPresentOpportunityMs", "allReadyMs", "drainedMs",
                 "peakRssBytes", "rssBytes", "allocatedBytes", "untrackedSheetWrites",
                 "restartedSheetHits", "verifiedArchive", "diskHits"):
        if isinstance(case.get(name), (int, float)):
            metrics[name] = case[name]
    if "independentReopens" in case:
        for entry, result in case["independentReopens"].items():
            metrics["reopen." + entry + ".diskHits"] = result["diskHits"]
        metrics["absentDurableSlots"] = len(case["missingDurableSheetIds"])
        metrics["installedSlots"] = case["after"]["activeSheetRows"]
    for name in ("PeakCount", "PeakBytes", "PendingCount", "Failed", "Retries", "Locked", "MissingEpochWrites"):
        metrics["writer." + name] = case["finalQueue"][name]
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, nargs="+")
    args = parser.parse_args()
    groups = defaultdict(list)
    for path in args.results:
        data = json.loads(path.read_text())
        for trial in data["results"]:
            base = (data["estimator"], trial["variant"], trial["order"], trial["mode"])
            for name, value in measurements(trial["case"]).items():
                groups[(*base, name)].append(value)
    w = csv.writer(sys.stdout)
    w.writerow(("estimator", "version", "order", "mode", "metric", "trials", "min", "median", "max"))
    for key, values in sorted(groups.items()):
        w.writerow((*key, len(values), min(values), median(values), max(values)))


if __name__ == "__main__":
    main()
