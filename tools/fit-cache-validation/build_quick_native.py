"""Build self-contained public UAT/V4/V5 pilot with identical logical slots and full histories."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import run
from native_pilot import digest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fit-cache-maintenance"))
from compact_store import compact


def runner(a, baseline):
    kind = "uat" if baseline else "candidate"
    target = a.kit / kind
    target.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        args = argparse.Namespace(core=a.core, caller=a.caller, dotnet=a.dotnet, source_hashes={})
        dll = run.build(args, Path(tmp), baseline=baseline)
        src = dll.parents[3]
        project = src / "Runner.csproj"
        data = project.read_text().replace(">Program</StartupObject>", ">NativeCachePilot</StartupObject>")
        project.write_text(data.replace("</DefineConstants>", ";QUICK_NATIVE</DefineConstants>"))
        for name in ("NativeCachePilot.cs", "QuickNativePilot.cs"):
            shutil.copyfile(HERE / name, src / name)
        subprocess.run([a.dotnet, "build", project, "-c", "Release", "--no-restore", "-v", "quiet",
                        "-p:UseSharedCompilation=false"], check=True)
        for name in ("Runner.dll", "Runner.deps.json", "Runner.runtimeconfig.json"):
            shutil.copyfile(dll.parent / name, target / name)
        return args.source_hashes[kind]


def cases(a):
    directory = a.kit / "cases"
    (directory / "blobs").mkdir(parents=True)
    groups = defaultdict(list)
    scale = json.loads(a.scale_report.read_text())
    kit = json.loads((a.large_pilot / "kit.json").read_text())
    for name, value in kit["provenance"]["matchingSettings"].items():
        if scale["metadata"][name] != value:
            raise ValueError("Different capacity fixture setting: " + name)
    for row in scale["samples"]:
        groups[row["key"]].append(row)
    rows = []
    used = set()
    independent = json.loads((a.large_pilot/"independent/samples.json").read_text())["samples"]
    for fmt in (5,15):
        repeat = [g for _,g in sorted(groups.items()) if len(g)>=4 and g[0]["fmt"]==fmt][:8]
        if len(repeat)!=8:
            raise ValueError("Need eight repeatedly witnessed keys of each format")
        for g in repeat:
            rows.extend((s, a.scale_corpus, "expanded") for s in g[:4])
            used.add(g[0]["key"])
        unique = sorted((s for s in independent if s["fmt"]==fmt and s["key"] not in used), key=lambda s:s["slot"])[:16]
        if len(unique)!=16 or len({s["key"] for s in unique})!=16:
            raise ValueError("Need sixteen independently solved keys of each format")
        rows.extend((s, a.large_pilot/"independent", "independent") for s in unique)
    for s, root, kind in rows:
        rel = Path(s["rawBody"])
        if rel.parent != Path("blobs") or digest(root / rel).upper()!=rel.stem.upper():
            raise ValueError("Unverified geometry in " + kind)
        shutil.copyfile(root / rel, directory / rel)
    (directory/"cases.json").write_text(json.dumps([dict(s,cohort=kind) for s,_,kind in rows], indent=2))
    return dict(independent=32, expanded=64, repeatedKeys=16, independentInputs=kit["provenance"]["independentSolveCount"],
                scaleMetadata=scale["metadata"], tenMillion=kit["provenance"]["tenMillionTier"]["outfits"])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for x in ("core","caller","large-pilot","scale-corpus","scale-report","kit"):
        p.add_argument("--"+x,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--uat-core",required=True)
    p.add_argument("--uat-caller",required=True)
    a=p.parse_args()
    for name in ("core","caller"):
        ref=getattr(a,"uat_"+name)
        if len(ref)!=40 or subprocess.check_output(["git","-C",getattr(a,name),"rev-parse",ref+"^{commit}"],text=True).strip()!=ref:
            p.error("UAT source needs a full verified commit")
    run.BASE_CORE=a.uat_core; run.BASE_CALLER=a.uat_caller
    a.kit=a.kit.resolve()
    a.kit.mkdir(parents=True,exist_ok=False)
    provenance=cases(a)
    src={label:runner(a, baseline) for label,baseline in (("uat",True),("candidate",False))}
    seeds=a.kit/"seeds";seeds.mkdir()
    for arm,prog in (("UAT","uat"),("V4","candidate")):
        install=seeds/arm;install.mkdir()
        subprocess.run([a.dotnet, a.kit/prog/"Runner.dll","seed",install,a.kit/"cases",
                        "windows" if sys.platform=="win32" else "linux"],check=True)
    dbpath=Path("ClothingFitCache59/fits.sqlite3")
    compact(seeds/"V4"/dbpath, "prefix4")
    shutil.copytree(seeds/"V4",seeds/"V5")
    report=compact(seeds/"V5"/dbpath, "templates")
    if report["schema"]!=5:raise RuntimeError("Quick V5 arm did not actually select V5")
    with sqlite3.connect(seeds/"V5"/dbpath) as db:
        linked,=db.execute("select count(*) from fits where typeof(k)='integer'").fetchone()
    db.close()
    if not 0<linked<96:raise RuntimeError("Expected both linked and inline cases")
    for name in ("quick_native.py","native_pilot.py","profile_closed_cache.py","QUICK_NATIVE.md","WINDOWS_FIRST_PIXEL.md"):
        shutil.copyfile(HERE/name,a.kit/name)
    metadata=dict(arms={"UAT":"uat","V4":"candidate","V5":"candidate"}, schemas={"UAT":0,"V4":4,"V5":5},
        linked=linked, fixture=provenance, uatCore=a.uat_core, uatCaller=a.uat_caller, sourceSha256=src,
        candidateCore=subprocess.check_output(["git","-C",a.core,"rev-parse","HEAD"],text=True).strip(),
        candidateCaller=subprocess.check_output(["git","-C",a.caller,"rev-parse","HEAD"],text=True).strip())
    metadata["files"]={f.relative_to(a.kit).as_posix():digest(f) for f in sorted(a.kit.rglob("*")) if f.is_file()}
    (a.kit/"quick-kit.json").write_text(json.dumps(metadata,indent=2))


if __name__=="__main__":
    main()
