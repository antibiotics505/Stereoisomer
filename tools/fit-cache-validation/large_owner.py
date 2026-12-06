"""Run the paired end-to-end sheet handoff on closed copies of two large capacity stores."""
import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

import cold_owner
import frames
import installed_verify
import provider_ab
import scale_compare
from receipt_wire import canonical_receipt


def hashfile(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def target_rows(dbpath, small):
    # Read only the measured addresses. A menu-wide scan of the background catalogue
    # would hide the latency of the foreground operation we are exercising.
    fields="""SELECT f.k,f.fmt,f.receipt,h.data FROM fits f LEFT JOIN payloads h
              ON h.id=f.h WHERE f.addr=?"""
    with sqlite3.connect(dbpath.as_uri()+"?mode=ro&immutable=1",uri=True) as db, \
         sqlite3.connect(small.as_uri()+"?mode=ro&immutable=1",uri=True) as ref:
        n=0
        for addr, in ref.execute("SELECT addr FROM fits"):
            got=db.execute(fields,(addr,)).fetchone()
            expect=ref.execute(fields,(addr,)).fetchone()
            if got!=expect or canonical_receipt(got[2]) is None:
                raise ValueError("Foreground key, format, receipt or history differs from the authentic seed")
            n+=1
    return n


def prepare(a):
    bins=json.loads((a.build/"build"/"binaries.json").read_text())
    stores={}
    digest=None
    for name,source in (("baseline",a.previous),("candidate",a.candidate)):
        src=source.resolve(strict=True)
        root=(a.work/name/"install").resolve()
        dest=root/"ClothingFitCache59"
        dest.mkdir(parents=True)
        path=dest/"fits.sqlite3"
        installed_verify.snapshot(src,dest)
        raw=bins["variants"][name]["provider"]
        exe=Path(raw["historical"])
        with sqlite3.connect(src.as_uri()+"?mode=ro&immutable=1",uri=True) as db:
            background=db.execute("SELECT count(*) FROM fits").fetchone()[0]
        save=root.parent/"first-save";save.mkdir()
        r=cold_owner.invoke(a,exe,"sheet-contact",(root,save))
        provider_ab.verify_worker(r,a.rows,0,digest)
        digest=r["digest"]
        template=a.build/"templates"/(name+"-provider")/"install"/"ClothingFitCache59"/"fits.sqlite3"
        if target_rows(path,template.resolve())!=a.rows:
            raise ValueError("Wrong number of authentic target receipts")
        with sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True) as db:
            if db.execute("SELECT count(*) FROM fits").fetchone()[0]!=background+a.rows:
                raise ValueError("Seed unexpectedly replaced an existing fit")
        stores[name]={"root":root,"exe":exe,"digest":digest,"initialRows":background,"file":path,
                      "sha256":hashfile(path),"mtime":path.stat().st_mtime_ns,"size":path.stat().st_size,
                      "seedingOwnerMs":r["raw"]["ownerFrameWorkMs"][:r["activeFrames"]],
                      "seedFirstMs":r["firstReadyMs"]}
    return stores


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("previous","candidate","build","work","output"):
        p.add_argument("--"+key,required=True,type=Path)
    p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--disk-pressure",action="store_true",help="Run a bounded same-volume fsync peer during each foreground process")
    p.add_argument("--pages",nargs="+",choices=("evict","warm"),default=["evict","warm"])
    prep=p.add_mutually_exclusive_group()
    prep.add_argument("--prepare-only",action="store_true")
    prep.add_argument("--use-prepared",action="store_true")
    a=p.parse_args()
    if a.repeats<1:p.error("Need at least one pair")
    a.rows,a.vertices,a.period_ms,a.burst=96,256,8,4
    a.build=a.build.resolve()
    seed_file=a.work/"verified-seeds.json"
    if a.use_prepared:
        proof=json.loads(seed_file.read_text())
        background=proof["background"]
        stores=proof["arms"]
        for s in stores.values():
            for field in ("root","file","exe"):s[field]=Path(s[field])
            if hashfile(s["file"])!=s["sha256"] or hashfile(s["exe"])!=s["runnerSha256"]:
                raise ValueError("Prepared store or runner changed")
    else:
        background=scale_compare.compare(a.previous,a.candidate)
        stores=prepare(a)
        for s in stores.values():s["runnerSha256"]=hashfile(s["exe"])
        seed_file.write_text(json.dumps(dict(background=background,arms=stores),default=str)+"\n")
        if a.prepare_only:return
    results=[]
    for repeat in range(a.repeats):
        for order in ("forward","reverse"):
            for policy in (a.pages if repeat%2==0 else reversed(a.pages)):
                for name in (("baseline","candidate") if order=="forward" else ("candidate","baseline")):
                    s=stores[name]
                    save=Path(tempfile.mkdtemp(prefix="new-profile-",dir=s["root"].parent))
                    pages=cold_owner.control_pages((s["root"],save),policy)
                    with (frames.pressure(s["root"].parent) if a.disk_pressure else nullcontext(None)) as io:
                        row=cold_owner.invoke(a,s["exe"],"sheet-contact",(s["root"],save))
                    provider_ab.verify_worker(row,a.rows,a.rows,s["digest"])
                    if row["committedThisPhase"] or row["solved"] or any(save.iterdir()):
                        raise ValueError("Cross-save read modified the install or used a fresh solve")
                    save.rmdir()
                    results.append(dict(arm=name,order=order,trial=repeat+1,pages=pages,fsyncPeer=io,
                        wallMs=row["raw"]["ownerFrameWorkMs"][:row["activeFrames"]],
                        runtimeFrames=row["runtime"]["frames"][:row["activeFrames"]],firstReadyMs=row["firstReadyMs"],
                        rss=row["peakRssBytes"],hits=row["diskHits"],writes=row["committedThisPhase"]))
    summary={}
    for name,s in stores.items():
        if (s["mtime"],s["sha256"])!=(s["file"].stat().st_mtime_ns,hashfile(s["file"])):
            raise ValueError("A repeated read changed the durable database")
        for policy in a.pages:
            group=[r for r in results if r["arm"]==name and r["pages"]["mode"]==policy]
            summary[name+"-"+policy]=dict(owner=cold_owner.quant([v for r in group for v in r["wallMs"]]),
                                            firstReady=cold_owner.quant([r["firstReadyMs"] for r in group]))
    fields=("digest","runnerSha256","initialRows","sha256","size","seedingOwnerMs","seedFirstMs")
    a.output.write_text(json.dumps(dict(background=background,arms={k:{f:s[f] for f in fields} for k,s in stores.items()},
            summary=summary,runs=results),separators=(",",":"))+"\n")


if __name__=="__main__":
    main()
