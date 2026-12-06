"""End-to-end low-reuse and historical handoffs on a million-outfit changing-history catalogue."""
import argparse
from contextlib import closing
from collections import defaultdict
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

import cold_owner
import frames
import identity
import installed_verify
import provider_ab

PINS=("bb484c5c511eb3c5daf34ce7e34e992861171f1e","aad3616c2c5942fbe758f4b494d993c6b77348a8")
MEMBERS=("baseline","candidate")


def variant(a,raw,name,*,nonidentity=False):
    """Keep original shared-surface executables intact. Change only generated stimulus and seed order."""
    original=Path(raw["exe"])
    src=original.parents[3]
    dest=a.work/"variants"/name
    if dest.exists():raise ValueError(f"Use a fresh build destination {dest}")
    shutil.copytree(src,dest,ignore=shutil.ignore_patterns("bin","obj"))
    perf=dest/"FramePerf.cs"
    change=provider_ab.change
    # Reuse public torso/skirt fixture topology, waist, hem, pleats and normals.
    # The fixture owns these arrays before the measured owner starts.
    corpus=(cold_owner.HERE/"CorpusSheets.cs").read_text()
    surface=corpus[corpus.index("    static Part Surface("):corpus.index("    static byte[] Vectors(")]
    # The historical provider fixture caches topology independently of its mock mesh.
    # The corpus factory sets the final topology after creating the fixture Part.
    surface=surface.replace("part.mesh.triangles=faces;", "part.mesh.triangles=faces;part.Topology[0]=faces;")
    manifests=json.loads(a.manifest.read_text())
    sweep_count=int(manifests["sweepSamplesPerSolver"])
    if sweep_count<=0: raise ValueError("Positive contour sweep count required")
    unique={}
    for r in manifests["rows"]:
        if r["format"]==15 and (not nonidentity or r["source"]!=r["result"]):
            unique.setdefault(r["result"],r)
    pool=list(unique.values())
    if len(pool)<104:raise ValueError("Need at least 104 distinct accepted public solver results")
    targets=[pool[i*(len(pool)-1)//103] for i in range(104)]
    ids=",".join(str(int(r["shape"].removeprefix("Contour"))) for r in targets)
    change(perf,"    static Part Cylinder(",surface+f"    static readonly int[] contourIds=[{ids}];\n    static Part Cylinder(")
    change(dest/"GameFixture.cs","fixedAbove=.95f,freeBelow=.2f","fixedAbove=.89f,freeBelow=.2f")
    change(dest/"GameFixture.cs","maxMove=.24f,maxStretch=1.6f","maxMove=.12f,maxStretch=1.6f")
    (dest/"witnesses.json").write_text(json.dumps(targets,indent=2))

    change(perf,"var callbacks=new bool[n];","""var bodies=new Part[n];
        var callbacks=new bool[n];""")
    change(perf,'for(int i=0;i<n;i++)AutomaticClothingFit59.SetSheet($"cloth{Def(i)}",mesh);','''for(int i=0;i<n;i++){
            int variation=contourIds[offset==0?(evenOnly?2*i:i):96+i],style=variation%3;
            float width=1f+.07f*variation/CONTOUR_COUNT,depth=1f+.052f*variation/CONTOUR_COUNT;
            bodies[i]=Surface(48,25,width,depth,0,-1,variation);
            var garment=Surface(style==0?16:32,style==0?12:style==1?19:24,
                (style==1?1.04f:1f),(style==0?1f:style==1?1.04f:1.03f),
                style==0?.006f:style==1?.012f:.013f,style,0);
            AutomaticClothingFit59.SetSheet($"cloth{Def(i)}",garment);
        }'''.replace('CONTOUR_COUNT',str(sweep_count)))
    change(perf,'new FixtureSelection($"cloth{Def(i)}",body)', 'new FixtureSelection($"cloth{Def(i)}",bodies[i])')
    change(perf,'Fit($"cloth{Def(id)}","shape",body,', 'Fit($"cloth{Def(id)}","shape",bodies[id],')
    change(perf,"int Def(int i)=>offset+(evenOnly?i*2:i);","int Def(int i)=>1000+offset+(evenOnly?i*2:i);")
    change(perf,"var receipt=receipts[id];","""var receipt=receipts[id];
                if(!redraw)currentStore!.Remember(receipt.Slot.Outfit);""")
    change(perf,"var callbacks=new bool[n];","""bool seeding=Environment.GetEnvironmentVariable("FIT_SERIAL_HISTORY")=="1";
        var callbacks=new bool[n];""")
    change(perf,"changed:synchronous?null:", "changed:synchronous||seeding?null:")
    # Directory lifetime is a single priming trial even when the measured install is shared.
    if (dest/"OwnerLatency.cs").exists():
        change(dest/"OwnerLatency.cs",'Path.Combine(Path.GetDirectoryName(install)!,"disposable-prime")',
           'Path.Combine(Path.GetDirectoryName(saves)!,"disposable-prime")')
    identity.compile_project(a.dotnet,dest/"Runner.csproj")
    return str(dest/original.relative_to(src))


def hashfile(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()


def dbpath(root):
    return root/"ClothingFitCache59"/"fits.sqlite3"


def rows(path,query,args=()):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)) as conn:
        return conn.execute(query,args).fetchall()


def prepare(a,bins,names):
    a.work.mkdir(parents=True,exist_ok=True)
    for name in names:
        raw=bins["variants"][name]["provider"]
        low_exe=variant(a,raw,name)
        root=a.work/name/"install";store=dbpath(root);store.parent.mkdir(parents=True)
        source=(a.previous if name=="baseline" else a.candidate).resolve(strict=True)
        installed_verify.snapshot(source,store.parent)
        n0=rows(store,"SELECT count(*) FROM fits")[0][0]
        if n0<1000000:raise ValueError("Need a million-row background store")
        info=dict(contourManifest=hashfile(a.manifest),source=hashfile(source),initialRows=n0,arm=name,targets={})
        for workload,exe in (("shared",raw["historical"]),("distinct",low_exe)):
            # Changing an existing slot's geometry must not be conflated with two separate
            # valid results. Use distinct addresses for the alternate low-reuse stimulus.
            if workload=="distinct":os.environ["FIT_SERIAL_HISTORY"]="1"
            with tempfile.TemporaryDirectory(dir=a.work) as tmp:
                t=Path(tmp);tiny=t/"tiny"/"install";tiny.mkdir(parents=True);save=t/"save";save.mkdir()
                small=cold_owner.invoke(a,exe,"sheet-contact",(tiny,save))
                sr=cold_owner.invoke(a,exe,"sheet-contact",(root,save))
                provider_ab.verify_worker(small,a.rows,0)
                provider_ab.verify_worker(sr,a.rows,0,small["digest"])
                if sr["committedThisPhase"]!=a.rows:raise ValueError("Missing first writes")
                if workload=="distinct":
                    expected=hashlib.sha256()
                    witnesses=json.loads((a.work/"variants"/name/"witnesses.json").read_text())
                    for w in witnesses[:a.rows]:expected.update((a.manifest.parent/w["result"]).read_bytes())
                    if sr["digest"].lower()!=expected.hexdigest():raise ValueError("Solver output differs from corpus witnesses")
                sm=dbpath(tiny)
                addresses=[r[0] for r in rows(sm,"SELECT addr FROM fits ORDER BY addr")]
                counts=rows(sm,"SELECT count(distinct p),count(distinct b),count(distinct h) FROM fits")[0]
                if workload=="distinct" and (counts[0]!=a.rows or counts[2]!=a.rows):
                    raise ValueError(f"Expected one distinct solved packet and history per target: {counts}")
                # The existing catalogue may legally reuse a different basis packet. Validate
                # exact decoded geometry through a fresh asynchronous reopen, plus the
                # signature, receipt and historical snapshot on every target address.
                os.environ.pop("FIT_SERIAL_HISTORY",None)
                reopened=cold_owner.invoke(a,exe,"sheet-contact",(root,save))
                provider_ab.verify_worker(reopened,a.rows,a.rows,small["digest"])
                if reopened["committedThisPhase"]:raise ValueError("Reopening wrote rows")
                sql="""SELECT f.k,f.fmt,f.receipt,h.data FROM fits f LEFT JOIN payloads h
                          ON h.id=f.h WHERE f.addr=?"""
                for addr in addresses:
                    if rows(sm,sql,(addr,))!=rows(store,sql,(addr,)):
                        raise ValueError("Target address, key, receipt or captured history differs")
                # Public menu only on the tiny store, never prewarm the million-row menu.
                check=cold_owner.invoke(a,raw["exe"],"audit-records",(tiny,save))
                if check["count"]!=a.rows or check["unsupported"]:raise ValueError(check)
                info["targets"][workload]=dict(exe=exe,sha256=hashfile(Path(exe)),digest=sr["digest"],
                   actualWrites=sr["committedThisPhase"],bodies=counts[0],bases=counts[1],histories=counts[2],
                   seedReady=sr["firstReadyMs"],menuDigest=check["digest"])
            os.environ.pop("FIT_SERIAL_HISTORY",None)
        if rows(store,"SELECT count(*) FROM fits")[0][0]!=n0+2*a.rows:raise ValueError("Seed overwrote an existing slot")
        info.update(fileSha256=hashfile(store),size=store.stat().st_size,mtime=store.stat().st_mtime_ns)
        (root.parent/"seed.json").write_text(json.dumps(info,indent=2)+"\n")



def use_closed_seed(a,bins):
    """Test a new consumer against the exact closed store written in an earlier run."""
    old=a.retest_candidate.resolve(strict=True)
    info=json.loads((old/"seed.json").read_text())
    install=Path(info.get("installRoot",old/"install")).resolve(strict=True)
    file=dbpath(install)
    if hashfile(file)!=info["fileSha256"] or hashfile(a.manifest)!=info["contourManifest"]:
        raise ValueError("Closed seed file or contour manifest changed")
    raw=bins["variants"]["candidate"]["provider"]
    low_exe=variant(a,raw,"candidate")
    info["installRoot"]=str(install);info["seedProducer"]={k:t["sha256"] for k,t in info["targets"].items()}
    for kind,exe in (("shared",raw["historical"]),("distinct",low_exe)):
        target=info["targets"][kind]
        with tempfile.TemporaryDirectory(dir=a.work) as tmp:
            r=cold_owner.invoke(a,exe,"sheet-contact",(install,Path(tmp)))
        provider_ab.verify_worker(r,a.rows,a.rows,target["digest"])
        if r["committedThisPhase"]:raise ValueError("Reopening the closed seed rewrote rows")
        target.update(exe=exe,sha256=hashfile(Path(exe)))
    if hashfile(file)!=info["fileSha256"] or file.stat().st_mtime_ns!=info["mtime"]:
        raise ValueError("New consumer changed the frozen seed")
    fresh=a.work/"candidate";fresh.mkdir(parents=True)
    (fresh/"seed.json").write_text(json.dumps(info,indent=2)+"\n")


def run(a):
    roots={n:(a.baseline_seed if n=="baseline" and a.baseline_seed else a.work/n).resolve(strict=True) for n in MEMBERS}
    seeds={n:json.loads((roots[n]/"seed.json").read_text()) for n in MEMBERS}
    for w in ("shared","distinct"):
        a0,b0=(s["targets"][w] for s in seeds.values())
        if any(a0[f]!=b0[f] for f in ("digest","menuDigest","bodies","bases","histories")):
            raise ValueError(f"Paired foreground seeds differ in {w}")
    groups=defaultdict(list)
    runs=[]
    cond=[("shared",False,"warm",False),("distinct",False,"warm",True),
          ("distinct",False,"evict",True),("distinct",True,"warm",True),("distinct",True,"evict",True),("distinct",False,"busy",True),
          ("distinct",False,"empty",True),("shared",False,"swap-layout",False)]
    if a.skip_layout_crossover:
        cond=[c for c in cond if c[2]!="swap-layout"]
    if a.prefix_subset:
        cond=[c for c in cond if c[2] in ("warm","evict","busy") and not (c[1] and c[2]=="evict")]
    for rep in range(a.repeats):
        for tag,arms in (("AB",MEMBERS),("BA",MEMBERS[::-1])):
            blocks=cond[rep%len(cond):]+cond[:rep%len(cond)]
            for workload,prime,policy,diag in blocks if tag=="AB" else reversed(blocks):
                for n in arms:
                    storage=MEMBERS[1-MEMBERS.index(n)] if policy=="swap-layout" else n
                    seed=seeds[storage];root=Path(seed.get("installRoot",roots[storage]/"install"));f=dbpath(root)
                    t=seeds[n]["targets"][workload];exe=Path(t["exe"])
                    if f.stat().st_mtime_ns!=seed["mtime"] or hashfile(exe)!=t["sha256"]:raise ValueError("Provenance changed")
                    with tempfile.TemporaryDirectory(dir=a.work) as tmp:
                        save=Path(tmp)/"new-save";save.mkdir()
                        measured=root
                        if policy=="empty":
                            measured=save.parent/"install";measured.mkdir()
                        treatments=[]
                        for _ in range(5):
                            pages=cold_owner.control_pages((measured,save),"evict" if policy=="evict" else "warm")
                            treatments.append(dict(pages))
                            wrong=pages["residentAfter"] if policy=="evict" else pages["pages"]-pages["residentAfter"]
                            if not pages["error"] and wrong<=max(1,pages["pages"]*.01):break
                        else:
                            raise ValueError(f"Could not verify file residency before timing: {treatments}")
                        pages["attempts"]=treatments
                        with frames.pressure(save.parent) if policy=="busy" else nullcontext(None) as io:
                            rr=cold_owner.invoke(a,exe,"sheet-contact",(measured,save),study=diag,prime=prime)
                        misses=a.rows if policy=="empty" else 0
                        provider_ab.verify_worker(rr,a.rows,a.rows-misses,t["digest"])
                        if rr["solved"]!=misses or rr["committedThisPhase"]!=misses or any(save.iterdir()):
                            raise ValueError("Unexpected solve or write")
                        if misses:
                            fresh=save.parent/"second-profile";fresh.mkdir()
                            reopen=cold_owner.invoke(a,exe,"sheet-contact",(measured,fresh))
                            provider_ab.verify_worker(reopen,a.rows,a.rows,t["digest"])
                            if reopen["committedThisPhase"]:raise ValueError("Second profile rewrote rows")
                    active=rr["activeFrames"];wall=rr["raw"]["ownerFrameWorkMs"][:active]
                    r={k:rr[k] for k in ("firstReadyMs","firstPresentOpportunityMs","allReadyMs","drainedMs","diskHits","solved","Failures","peakRssBytes","peakUnadmitted","peakInProgress","finalQueue","committedThisPhase","afterOfferQueue","untrackedSheetWrites")}
                    r.update(arm=n,storage=storage,rep=rep+1,order=tag,workload=workload,prime=prime,pages=pages,fsyncPeer=io,diag=diag,
                            submitToDurable=rr["submitToDurableMs"],backlog=rr["raw"]["backlog"],owner=wall,intervals=rr["raw"]["frameIntervalMs"][:active-1] if "frameIntervalMs" in rr["raw"] else rr["frameIntervalMs"],
                            runtime={k:v[:active] if k=="frames" else v for k,v in rr["runtime"].items() if k in ("frames","columns","spans")},
                            study=rr.get("study"))
                    if diag and (r["study"]["primeHits"]!=(8 if prime else 0) or r["study"]["firstStoreOps"]["read"][-1]!=0):
                        raise ValueError("Prime or worker attribution failed")
                    runs.append(r)
                    key="/".join((n,workload,"prime" if prime else "fresh",policy));groups[key].append(r)
                    summary={k:dict(owner=cold_owner.quant([x for row in g for x in row["owner"]]),
                                  first=cold_owner.quant([row["firstReadyMs"] for row in g]),
                                  trialP95=[cold_owner.quant(row["owner"])["p95"] for row in g]) for k,g in groups.items()}
                    result=dict(baseline=PINS,seeds=seeds,workload=dict(rows=a.rows,vertices=a.vertices,periodMs=a.period_ms,burst=a.burst),runs=runs,summary=summary)
                    a.output.write_text(json.dumps(result,separators=(",",":")))
                    print(rep+1,tag,key,round(cold_owner.quant(wall)["p95"],3),flush=True)
    for n,seed in seeds.items():
        f=dbpath(Path(seed.get("installRoot",roots[n]/"install")))
        if f.stat().st_mtime_ns!=seed["mtime"] or hashfile(f)!=seed["fileSha256"]:raise ValueError("Read changed the database")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("work","build","previous","candidate","output","manifest"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--prefix-subset",action="store_true",help="Matched prefix-layout hot/cold pages, primed hot pages and same-disk fsync. Skip empty-store (defaults to schema 2) and swaps.")
    p.add_argument("--baseline-seed",type=Path,help="Reuse a closed baseline fixture and its prior SHA-checked frozen runners")
    p.add_argument("--skip-layout-crossover",action="store_true",help="Use independent producer/reader pairs when old binaries cannot read the opt-in layout")
    p.add_argument("--prepare",nargs="+",choices=MEMBERS)
    p.add_argument("--retest-candidate",type=Path,help="Bind a fresh candidate provider to a proven previous candidate fixture; verify its exact 96/96 result/reopen and unchanged file")
    a=p.parse_args();a.rows,a.vertices,a.period_ms,a.burst=96,256,8,4;a.work=a.work.resolve()
    bins=json.loads((a.build/"build/binaries.json").read_text())
    if tuple(bins["baseline"])!=PINS:raise ValueError("Wrong baseline")
    if a.retest_candidate:
        if a.prepare:p.error("Choose new producers or a closed seed for this preparation")
        a.work.mkdir(parents=True,exist_ok=True)
        use_closed_seed(a,bins)
    elif a.prepare:prepare(a,bins,a.prepare)
    else:run(a)


if __name__=="__main__":main()
