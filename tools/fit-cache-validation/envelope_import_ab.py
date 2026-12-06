"""Compare strong and weak lower-envelope keys on a byte-identical V4 import seed."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

import contour_migration as combined
import foreground_tail as tail
import identity
import provider_ab

PREVIOUS_CALLER = "5c36318bec3b7f9a599ebc62a62c524acce7a0e8"


def build(args, seed, old, probe):
    original = Path(seed["runner"])
    label = ("prior" if old else "candidate") + ("-count" if probe else "")
    dest = args.work / label
    shutil.copytree(original.parents[3], dest, ignore=shutil.ignore_patterns("bin", "obj"))
    source = dest / "AutomaticClothingFit59.cs"
    if old:
        previous = subprocess.check_output([
            "git", "-C", str(args.caller), "show", PREVIOUS_CALLER + ":Source/AutomaticClothingFit59.cs"
        ])
        source.write_bytes(previous)
    fingerprint = tail.hashfile(source)
    if probe:
        marker='public static GarmentEnvelope59 Envelope(Part part)'
        provider_ab.change(source,marker,'''
 internal static int FixtureEnvelopeLookups;
 public static GarmentEnvelope59 Envelope(Part part){
    Interlocked.Increment(ref FixtureEnvelopeLookups);
    return FixtureEnvelope(part);
 }
 static GarmentEnvelope59 FixtureEnvelope(Part part)''')
        frame=dest/'FramePerf.cs'
        provider_ab.change(frame,'string digest=Digest(n);','''string digest=Digest(n);
        int measuredLookups=AutomaticClothingFit59.FixtureEnvelopeLookups;
        if(mode=="sheet-real-auto")AutomaticClothingFit59.Envelope(sharedSheet!);''')
        provider_ab.change(frame,'mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,',
            'envelopeLookupCalls=measuredLookups,positiveControl=AutomaticClothingFit59.FixtureEnvelopeLookups-measuredLookups,mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,')
    identity.compile_project(args.dotnet, dest / "Runner.csproj")
    exe = next((dest / "bin/Release").glob("net*/Runner.dll"))
    return dict(seed, runner=str(exe), runnerSha=tail.hashfile(exe), sourceSha256=fingerprint)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["build", "seed", "work", "caller", "output"]:
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--count", action="store_true")
    args = parser.parse_args()

    args.rows, args.vertices, args.burst, args.period_ms = 96, 256, 4, 8
    args.archive_rows, args.archive_vertices = 256, 1024
    args.build = args.build.resolve()
    args.seed = args.seed.resolve()
    args.work = args.work.resolve()
    args.work.mkdir(exist_ok=True, parents=True)
    manifest = args.work / "envelopes.json"
    if args.prepare:
        original = json.loads((args.seed / "proof.json").read_text())["candidate"]
        original["installRoot"] = str(args.seed / "candidate/install")
        if original["schema"] != 4:
            raise ValueError("Expected an explicitly converted schema-4 fixture")
        variants = {}
        for arm in ("D", "E"):
            for probe in (False, True):
                label = arm + ("-count" if probe else "")
                variants[label] = build(args, original, old=arm == "D", probe=probe)
        manifest.write_text(json.dumps(variants))
        return

    variants = json.loads(manifest.read_text())
    runs = []
    orders = [("AB", ("D", "E"))]
    if not args.count:
        orders.append(("BA", ("E", "D")))
    for trial in range(1, (1 if args.count else args.repeats) + 1):
        for order, arms in orders:
            for arm in arms:
                seed = variants[arm + ("-count" if args.count else "")]
                result = combined.measured(args, arm, seed)
                result.update(order=order, trial=trial)
                runs.append(result)
                report = dict(
                    priorCaller=PREVIOUS_CALLER, seedSha=seed["seedSha"],
                    sourceDigest={key: value["sourceSha256"] for key, value in variants.items()},
                    runnerDigest={key: value["runnerSha"] for key, value in variants.items()},
                    backend="Same V4 snapshot on both arms", lookupProbed=args.count, runs=runs,
                )
                args.output.write_text(json.dumps(report))
                if (not result["exactReopen"] or not result["expectedMix"]
                        or result["untrackedWrites"] or result["q"]["PendingCount"]
                        or result["archive"] != args.archive_rows):
                    raise ValueError("Durability/population check failed")
                if args.count and result.get("positiveControl") != 1:
                    raise ValueError("Method entry positive control failed")
                print(trial, order, arm, flush=True)


if __name__ == "__main__":
    main()
