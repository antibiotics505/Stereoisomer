"""Build a portable, package-free native cache test kit from two public source trees."""
import argparse
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
from run import build, HERE
from native_pilot import digest
import sys
sys.path.insert(0, str(HERE.parent / "fit-cache-maintenance"))
from compact_store import compact


def runner(a, root, caller, dest):
    with tempfile.TemporaryDirectory() as tmp:
        args = argparse.Namespace(dotnet=a.dotnet, core=root, caller=caller, source_hashes={})
        dll = build(args, Path(tmp))
        source = dll.parents[3]
        for name in ("NativeCachePilot.cs", "NativeCacheReadOnly.cs"):
            shutil.copyfile(HERE / name, source / name)
        project = source / "Runner.csproj"
        project.write_text(project.read_text().replace(">Program</StartupObject>", ">NativeCachePilot</StartupObject>"))
        subprocess.run([a.dotnet, "build", project, "-c", "Release", "--no-restore", "-v", "quiet",
                        "-p:UseSharedCompilation=false"], check=True)
        dest.mkdir()
        for name in ("Runner.dll", "Runner.deps.json", "Runner.runtimeconfig.json"):
            shutil.copyfile(dll.parent / name, dest / name)
        return args.source_hashes["candidate"]


def cohort(dest, db, corpus, samples):
    dest.mkdir()
    (dest / "samples.json").write_text(json.dumps(dict(samples=samples), indent=2))
    for name in sorted({s["rawBody"] for s in samples}):
        src = Path(name)
        if src.parent != Path("blobs") or (corpus / src).resolve().name != src.name:
            raise ValueError("Unexpected generated blob path")
        (dest / src).parent.mkdir(exist_ok=True)
        shutil.copyfile(corpus / src, dest / src)
    if any(Path(str(db) + ext).exists() and Path(str(db) + ext).stat().st_size for ext in ("-wal", "-journal")):
        raise ValueError("Close and checkpoint source fixture")
    schemas = {}
    for layout, flag in (("v4","prefix4"), ("selected","templates")):
        tmp = dest / "fits.sqlite3"
        shutil.copyfile(db, tmp)
        converted = compact(tmp, flag)
        schemas[layout] = converted["schema"]
        print(converted, flush=True)
        tmp.rename(dest / (layout + ".sqlite3"))
    return schemas


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("prior-core","prior-caller","core","caller","scale-db","scale-report","scale-corpus","ten-report",
                "solve-db","solve-corpus","kit"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--dotnet", default="dotnet")
    a = p.parse_args()
    a.kit.mkdir(parents=True, exist_ok=False)
    scale = json.loads(a.scale_report.read_text())
    large = json.loads(a.ten_report.read_text())
    fields = ("manifest_sha256","compact_history","compact_receipt","canonical_quality","distinct_ordered_garments",
              "history_cadence","unique_label_suffix","body_reuse","complete_templates")
    if any(scale["metadata"][k] != large["metadata"][k] for k in fields):
        raise ValueError("Pilot generator settings differ from ten-million source")
    if max(t["outfits"] for t in large["tiers"]) != 10_000_000 or digest(a.scale_corpus / "manifest.json") != scale["metadata"]["manifest_sha256"]:
        raise ValueError("Ten-million link missing")
    sources = {name:runner(a, repo, caller, a.kit / name) for name, repo, caller in
               (("prior", a.prior_core, a.prior_caller), ("candidate", a.core, a.caller))}
    layouts = {"expanded":cohort(a.kit / "expanded", a.scale_db, a.scale_corpus, scale["samples"])}
    solved = json.loads((a.solve_corpus / "manifest.json").read_text())["rows"]
    rng = random.Random(241)
    chosen = rng.sample(solved, min(96, len(solved)))
    samples = [dict(slot=r["slotId"], key=r["key"], fmt=r["format"], shape=r["shape"], defs="\n".join(r["outfit"]),
                    target=r["target"], context=r["context"], index=r["index"], signature=r["signature"],
                    rawBody=r["body"], history=r["history"]) for r in chosen]
    layouts["independent"] = cohort(a.kit / "independent", a.solve_db, a.solve_corpus, samples)
    for name in ("native_pilot.py","readonly_pilot.py","NATIVE_PILOT.md"):
        shutil.copyfile(HERE / name, a.kit / name)
    provenance = dict(matchingSettings={k:scale["metadata"][k] for k in fields},
                      tenMillionTier=large["tiers"][-1], sourceScaleSha256=digest(a.scale_db),
                      independentSolveCount=len(solved), independentSourceSha256=digest(a.solve_db),
                      publicSourceSha256=sources, solverFixture=solved[0].get("profile"),
                      target="managed public storage/provider, package-free, no game host")
    arms = {"F-v4":["prior","v4"], "C-v4":["candidate","v4"], "C-selected":["candidate","selected"]}
    files = {f.relative_to(a.kit).as_posix():digest(f) for f in sorted(a.kit.rglob("*")) if f.is_file()}
    (a.kit/"kit.json").write_text(json.dumps(dict(arms=arms,schemas=layouts,cohorts=["expanded","independent"],
                         provenance=provenance,files=files),indent=2))


if __name__ == "__main__":
    main()
