"""Change only the storage layout while replaying a genuine F 48-hit/48-miss import."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile
import subprocess

import cold_owner
import contour_migration
import foreground_tail as tail
import identity
import installed_verify
import scale_compare


def install_final_store(project, caller):
    store_name = "FitStore.cs"
    probe_lines = ('using var firstRead=new global::FramePerf.StudySlice("read");\n\n',
                   'using var firstWrite=format==15?new global::FramePerf.StudySlice("write"):default;\n\n')
    source_path = project / store_name
    measured = source_path.read_text()
    instrument_free = measured
    for line in probe_lines:
        if instrument_free.count(line) != 1:
            raise ValueError("Unexpected provider instrumentation")
        instrument_free = instrument_free.replace(line, "")
    release = subprocess.check_output(["git", "-C", str(caller), "show",
        "fcd833cb3d1a7c7bffd9377680bfdf58eb361e92:Source/FitStore.cs"]).decode()
    if instrument_free != release:
        raise ValueError("Expected the published caller F under the two timing markers")
    production_path = caller / "Source" / store_name
    body = production_path.read_text()
    for marker, line in zip(("        var data=Packed(slot?.Id,key,Sheet,", "        if(receipt!=null)history??="),probe_lines):
        if body.count(marker) != 1:
            raise ValueError("Attach the existing measurement hooks to the new producer")
        body = body.replace(marker,line+marker)
    source_path.write_text(body)
    return tail.hashfile(production_path)


def prepare(args):
    seed4 = json.loads((args.seed / "proof.json").read_text())["candidate"]
    seed4.setdefault("installRoot", str(args.seed.resolve() / "candidate/install"))
    src = Path(seed4["runner"]).parents[3]
    project = args.work / "project"
    shutil.copytree(src, project, ignore=shutil.ignore_patterns("bin", "obj"))
    source = args.core / "SharedCore/Source"
    hashes = {}
    for name in ("FitCacheDatabaseV2.cs", "FitGeometryEncoding.cs", "FitSqlite.cs"):
        shutil.copy2(source / name, project / name)
        hashes[name] = tail.hashfile(project / name)
    if args.caller:
        hashes["FitStore.cs"] = install_final_store(project,args.caller)
    identity.compile_project(args.dotnet, project / "Runner.csproj")
    exe = next((project / "bin/Release").glob("net*/Runner.dll"))
    released = dict(seed4)
    seed4.update(runner=str(exe), runnerSha=tail.hashfile(exe))
    install = args.work / "template/install"
    compact = tail.dbpath(install)
    compact.parent.mkdir(parents=True)
    installed_verify.snapshot(args.background, compact.parent)
    if tail.rows(compact, "PRAGMA user_version") != [(5,)]:
        raise ValueError("Expected a checkpointed schema 5 background")
    with tempfile.TemporaryDirectory(dir=args.work) as save:
        os.environ["FIT_SERIAL_HISTORY"] = "1"
        seed = cold_owner.invoke(args, exe, "sheet-real-even", (install, Path(save)), n=48)
        if seed["solved"] != 48 or seed["committedThisPhase"] != 48:
            raise ValueError("Could not seed 48 low-reuse real results")
        del os.environ["FIT_SERIAL_HISTORY"]
    old = tail.dbpath(Path(seed4["installRoot"]))
    full = scale_compare.compare(old, compact)
    assert full["records"] == seed4["background"] + 48
    seed5 = dict(seed4, installRoot=str(install), seedSha=tail.hashfile(compact),
                 sourceSha=tail.hashfile(args.background), schema=5, seedSize=compact.stat().st_size)
    slots = [bytes.fromhex(key) for key in seed4["initial"]]
    def get_count(query):
        return tail.rows(compact, query, tuple(slots))[0][0]
    bind = ",".join("?" for _ in slots)
    physical = get_count("SELECT count(*) FROM fits WHERE typeof(k)='integer' AND addr IN (" + bind + ")")
    proof = dict(completeSeedAudit=full, foregroundTemplated=physical, foregroundSeeded=len(slots),
                 sourceHashes=hashes, matchedRunner=seed4["runnerSha"], seeds={
                     label:{key:v[key] for key in ("seedSha","seedSize","background","schema","digest")}
                     for label,v in (("V4",seed4),("V5",seed5))})
    catalogs={"V4":seed4,"V5":seed5}
    if args.caller:
        catalogs={"F":released,**catalogs}
        proof["publishedRunner"]=released["runnerSha"]
    (args.work / "catalogs.json").write_text(json.dumps(catalogs))
    args.output.write_text(json.dumps(proof,indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("core","seed","build","work","background","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--caller",type=Path,help="Also measure the pinned F runner and rebuild the v4/v5 runner from the final caller")
    p.add_argument("--prepare",action="store_true")
    p.add_argument("--pages",choices=("warm","evict"),default="warm")
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--dotnet",default="dotnet")
    a=p.parse_args()
    a.work=a.work.resolve()
    a.seed=a.seed.resolve()
    a.build=a.build.resolve()
    a.work.mkdir(exist_ok=True,parents=True)
    a.rows,a.vertices,a.period_ms,a.burst,a.archive_rows,a.archive_vertices=96,256,8,4,256,1024
    if a.prepare:
        prepare(a)
        return
    seeds=json.loads((a.work/"catalogs.json").read_text())
    rows=[]
    for trial in range(1,a.repeats+1):
        arms=tuple(seeds)
        for order,pair in (("AB",arms),("BA",tuple(reversed(arms)))):
            for schema in pair:
                row=contour_migration.measured(a,schema,seeds[schema],record_history_changes=True,
                    page_policy=a.pages,reopen_policy=a.pages)
                row.update(order=order,trial=trial)
                rows.append(row)
                a.output.write_text(json.dumps(dict(pair="storage-"+a.pages,cases=rows),separators=(",",":")))
                print(trial,order,schema,row["hits"],row["solved"],flush=True)


if __name__ == "__main__":
    main()
