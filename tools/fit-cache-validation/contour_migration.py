"""Drive actual new reads, new writes and automatic archival imports concurrently on a changing-history catalogue."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

import cold_owner
import foreground_tail as tail
from history_layouts import Codec
import identity
import installed_verify
from outfit_scale import string
import provider_ab


def traces(a,arm):
    builds=json.loads((a.build/"build/binaries.json").read_text())
    if tuple(builds["baseline"])!=tuple(a.baseline_refs):raise ValueError("Unexpected pinned baseline")
    provider=Path(builds["variants"][arm]["provider"]["exe"])
    full=a.build/"build"/arm/"full-migration"/provider.relative_to(provider.parents[3])
    exe=Path(tail.variant(a,{"exe":str(full)},arm,nonidentity=a.nonidentity_contours))
    src=exe.parents[3]
    frame=src/"FramePerf.cs"
    change=provider_ab.change
    change(frame,"static double lastStart;","""static double lastStart;
    internal static readonly Dictionary<string,OutfitKey[]> OfferedHistories=new();""")
    change(frame,"mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,",
           "offeredHistories=OfferedHistories,mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,")
    f=src/"SheetFitWork59.cs"
    change(f,"fitted.WriteCompletion=publication.Submit(history,deferred:true);",
           "if(receipt!=null)global::FramePerf.OfferedHistories[receipt.Slot.Id]=history;\n  fitted.WriteCompletion=publication.Submit(history,deferred:true);")
    identity.compile_project(a.dotnet,src/"Runner.csproj","--no-restore")
    return exe


def read_fields(path,addr):
    key,fmt,receipt,history=tail.rows(path,"""SELECT k,fmt,receipt,h.data FROM fits f
                     JOIN payloads h ON h.id=f.h WHERE f.addr=?""",(addr,))[0]
    if isinstance(key,int):
        key,prefix=tail.rows(path,"SELECT k,prefix FROM fit_templates WHERE id=?",(key,))[0]
        if receipt is not None:receipt=prefix+receipt
    return key,fmt,receipt,history


def prepare(a):
    a.work.mkdir(parents=True,exist_ok=True)
    result={}
    for arm in tail.MEMBERS:
        exe=traces(a,arm)
        install=a.work/arm/"install";database=tail.dbpath(install)
        database.parent.mkdir(parents=True)
        source=(a.previous if arm=="baseline" else a.candidate).resolve(strict=True)
        installed_verify.snapshot(source,database.parent)
        background=tail.rows(database,"SELECT count(*) FROM fits")[0][0]
        if background<1000000:raise ValueError("Expected large varying-history input")
        with tempfile.TemporaryDirectory(dir=a.work) as tmp:
            tmp=Path(tmp)
            save=tmp/"save";save.mkdir()
            os.environ["FIT_SERIAL_HISTORY"]="1"
            r=cold_owner.invoke(a,exe,"sheet-real-even",(install,save),n=48)
            provider_ab.verify_worker(r,48,0)
            if r["committedThisPhase"]!=48:raise ValueError("Warm seed missing")
            even=tmp/"even"/"install";even.mkdir(parents=True)
            cold_owner.invoke(a,exe,"sheet-real-even",(even,save),n=48)
            witness=tmp/"all"/"install";witness.mkdir(parents=True)
            oracle=cold_owner.invoke(a,exe,"sheet-contact",(witness,save))
            os.environ.pop("FIT_SERIAL_HISTORY",None)
            vector_hash=hashlib.sha256()
            for w in json.loads((a.work/"variants"/arm/"witnesses.json").read_text())[:96]:
                vector_hash.update((a.manifest.parent/w['result']).read_bytes())
            if oracle["digest"].lower()!=vector_hash.hexdigest():raise ValueError("Corpus bits differ")
            public={addr.hex():[key.hex(),fmt,receipt.hex()] for addr,key,fmt,receipt in tail.rows(tail.dbpath(witness),"SELECT addr,k,fmt,receipt FROM fits")}
            evens={addr.hex():read_fields(database,addr)[3].hex() for addr, in tail.rows(tail.dbpath(even),"SELECT addr FROM fits")}
            if len(evens)!=48 or len(set(evens.values()))!=48 or len(public)!=96:
                raise ValueError("Expected distinct incumbent histories")
            result[arm]=dict(runner=str(exe),runnerSha=tail.hashfile(exe),sourceSha=tail.hashfile(source),
                 seedSha=tail.hashfile(database),seedSize=database.stat().st_size,background=background,
                 digest=oracle['digest'],initial=evens,known=public,schema=tail.rows(database,"PRAGMA user_version")[0][0])
    if result["baseline"]["known"]!=result["candidate"]["known"] or result["baseline"]["initial"]!=result["candidate"]["initial"]:
        raise ValueError("Foreground cohorts differ between arms")
    (a.work/"proof.json").write_text(json.dumps(result))


def rebind(a):
    previous=a.retest_seed.resolve(strict=True)
    seeds=json.loads((previous/"proof.json").read_text())
    a.work.mkdir(parents=True,exist_ok=True)
    for arm,seed in seeds.items():
        install=Path(seed.get("installRoot",previous/arm/"install")).resolve(strict=True)
        if tail.hashfile(tail.dbpath(install))!=seed["seedSha"]:
            raise ValueError("Closed half-populated seed file changed")
        seed["installRoot"]=str(install)
    target=seeds["candidate"];target["producerSha"]=target["runnerSha"]
    exe=traces(a,"candidate")
    target.update(runner=str(exe),runnerSha=tail.hashfile(exe))
    (a.work/"proof.json").write_text(json.dumps(seeds))


def measured(a,arm,seed,*,record_history_changes=False,page_policy="warm",reopen_policy=None):
    rfile=Path(seed["runner"])
    if tail.hashfile(rfile)!=seed["runnerSha"]:raise ValueError("Runner changed")
    codec=Codec()
    with tempfile.TemporaryDirectory(dir=a.work) as tmp:
        tmp=Path(tmp)
        install=tmp/"install";db=tail.dbpath(install);db.parent.mkdir(parents=True)
        installed_verify.snapshot(tail.dbpath(Path(seed.get("installRoot",a.work/arm/"install"))),db.parent)
        if tail.hashfile(db)!=seed["seedSha"]:raise ValueError("Seed changed")
        save=tmp/"save";shutil.copytree(a.build/"templates"/"v1"/"saves",save)
        def control(paths,policy):
            pages=[]
            for _ in range(5):
                v=cold_owner.control_pages(paths,policy);pages.append(v)
                resident=v["residentAfter"]/max(1,v["pages"])
                if not v["error"] and (resident>=.99 if policy=="warm" else resident<=.01):return pages
            raise ValueError(("File-page policy failed",policy,pages))
        pages=control((install,save),page_policy)
        row=cold_owner.invoke(a,rfile,"sheet-real-auto",(install,save),study=True)
        if row["digest"]!=seed["digest"] or any(save.rglob("*.fit")):
            raise ValueError("Wrong presented geometry digest or unfinished legacy retirement")
        pre_count=tail.rows(db,"SELECT count(*) FROM fits")[0][0]
        hist=row['offeredHistories'];snapshots=set();missing=[];changed_histories=[]
        present={addr.hex() for addr, in tail.rows(db,
                   "SELECT addr FROM fits WHERE addr IN ("+",".join("?" for _ in seed["known"])+")",
                   tuple(bytes.fromhex(addr) for addr in seed["known"]))}
        for addr,(key,fmt,receipt) in seed["known"].items():
            if addr not in present:
                if addr in seed["initial"]:raise ValueError(("Missing incumbent before reopen",addr))
                missing.append(addr);continue
            data=read_fields(db,bytes.fromhex(addr))
            if [data[0].hex(),data[1],data[2].hex()]!=[key,fmt,receipt]:raise ValueError("Slot differs from independent producer")
            if addr in seed['initial']:
                if data[3].hex()!=seed['initial'][addr]:
                    if not record_history_changes:raise ValueError("Incumbent history replaced")
                    old=bytes.fromhex(seed['initial'][addr])
                    submitted=hist.get(addr[2:].upper())
                    offered=(bytes([len(submitted)])+b"".join(string(e["Shape"])+string(e["OrderedDefs"])
                             for e in submitted)) if submitted is not None else None
                    old_history=codec.expand(old);new_history=codec.expand(data[3])
                    changed_histories.append(dict(address=addr,verifiedKey=key,verifiedFormat=fmt,
                        verifiedReceiptSHA256=hashlib.sha256(bytes.fromhex(receipt)).hexdigest(),
                        oldPacket=old.hex(),newPacket=data[3].hex(),oldHistory=old_history.hex(),
                        newHistory=new_history.hex(),sameDecodedHistory=old_history==new_history,
                        submittedThisRun=submitted,persistedSubmitted=new_history==offered))
            else:
                events=hist[addr[2:].upper()]
                raw=bytes([len(events)])+b"".join(string(e["Shape"])+string(e["OrderedDefs"]) for e in events)
                if codec.expand(data[3])!=raw:raise ValueError("Written history differs from captured per-slot history")
                snapshots.add(raw)
        n=row['activeFrames'];df=row['study'];windows=df['frames'][:n]
        overlap=[sum(max(0,min(e,y)-max(b,x)) for x,y,*_ in df['archiveSegments']) for b,e,*_ in windows]
        if pre_count!=seed["background"]+96+256-len(missing):
            raise ValueError(("Unexpected foreground, background or archive count",pre_count,len(missing)))
        attempts=[]
        for i in range(2):
            fresh=tmp/("check-profile-"+str(i));fresh.mkdir()
            cross_pages=control((install,fresh),reopen_policy) if reopen_policy and i==0 else None
            rr=cold_owner.invoke(a,rfile,"sheet-contact",(install,fresh),study=bool(cross_pages))
            if cross_pages:
                active=rr["activeFrames"]
                cross=dict(pages=cross_pages,owner=rr["raw"]["ownerFrameWorkMs"][:active],study=rr["study"],
                    first=rr["firstReadyMs"],firstPresent=rr["firstPresentOpportunityMs"],drained=rr["drainedMs"],
                    rss=rr["peakRssBytes"],hits=rr["diskHits"],solved=rr["solved"],commits=rr["committedThisPhase"],
                    digest=rr["digest"],q=rr["finalQueue"])
            attempts.append({k:rr[k] for k in ("diskHits","solved","digest","committedThisPhase","Failures")})
            if rr["diskHits"]==96 and rr["solved"]==0:break
        provider_ab.verify_worker(rr,96,96,seed["digest"])
        archive=cold_owner.invoke(a,rfile,"maintenance-verify-original",(install,fresh))["verified"]
        if archive!=256 or any(x["digest"]!=seed["digest"] for x in attempts):
            raise ValueError(("Wrong archive or re-open geometry",archive,attempts))
        if sum(x["committedThisPhase"] for x in attempts)!=len(missing):
            raise ValueError(("Reopen commit count differs from observed missing records",missing,attempts))
        return dict(arm=arm,**({"firstCrossProfile":cross} if reopen_policy else {}),**({"changedIncumbentHistories":changed_histories} if record_history_changes else {}),**{k:row[k] for k in ("envelopeLookupCalls","positiveControl") if k in row},reopenAttempts=attempts,exactReopen=len(attempts)==1,missingBeforeReopen=missing,
                    actualOverlap=any(overlap),untrackedWrites=row["untrackedSheetWrites"],owner=row["raw"]["ownerFrameWorkMs"][:n],study=df,overlap=overlap,first=row['firstReadyMs'],
                    firstPresent=row['firstPresentOpportunityMs'],allReady=row['allReadyMs'],drained=row['drainedMs'],
                    rss=row['peakRssBytes'],q=row['finalQueue'],backlog=row['raw']['backlog'],
                    hits=row["diskHits"],solved=row["solved"],commits=row['committedThisPhase'],catalogCommits=row['Commits'],
                    expectedMix=row["diskHits"]==48 and row["solved"]==48,archive=archive,reopened=96,
                    rowHistories=len(present),distinctNewHistories=len(snapshots),storeFailures=row['Failures'],firstFrame=row['firstFrame'],
                    pages=pages,frameIntervals=row['raw']['frameIntervalMs'][:n-1])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("build","work","previous","candidate","manifest","output"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--prepare",action="store_true")
    p.add_argument("--repeats",type=int,default=2)
    p.add_argument("--probe-waits",action="store_true",help="Build separate diagnostic programs and sample owner waits; use normal runs for tail comparisons")
    p.add_argument("--nonidentity-contours",action="store_true",help="Select only nonidentity solved contour targets")
    p.add_argument("--baseline-refs",nargs=2,default=tail.PINS,metavar=("CORE","CALLER"))
    p.add_argument("--retest-seed",type=Path,help="Build a fresh candidate and clone the earlier verified 48-hit closed seeds for mixed migration trials")
    a=p.parse_args();a.work=a.work.resolve();a.build=a.build.resolve();a.rows,a.vertices,a.period_ms,a.burst=96,256,8,4;a.archive_rows,a.archive_vertices=256,1024
    if a.retest_seed:
        if a.prepare:p.error("Choose new producer seeds or a verified previous seed")
        return rebind(a)
    if a.prepare:return prepare(a)
    seeds=json.loads((a.work/"proof.json").read_text());runs=[]
    if a.probe_waits:
        from migration_waits import instrument
        os.environ['FIT_WAIT_PROBE']='1'
        traced=tempfile.TemporaryDirectory(prefix='trace-',dir=a.work)
        for arm,seed in seeds.items():
            if tail.hashfile(Path(seed["runner"]))!=seed["runnerSha"]:raise ValueError("Original runner changed")
            dest=Path(traced.name)/arm
            exe=instrument(a,seed["runner"],dest)
            seed.update(runner=exe,runnerSha=tail.hashfile(Path(exe)))
    for i in range(a.repeats):
        for order,members in (("AB",tail.MEMBERS),("BA",tail.MEMBERS[::-1])):
            for arm in members:
                row=measured(a,arm,seeds[arm]);row.update(order=order,trial=i+1);runs.append(row)
                report=dict(baseline=a.baseline_refs,probe=a.probe_waits,source={k:{f:v[f] for f in ('producerSha','runnerSha','sourceSha','seedSha','seedSize','background','digest','schema') if f in v} for k,v in seeds.items()},
                            runs=runs,failedMix=sum(not r['expectedMix'] for r in runs),
                            failedOverlap=sum(not r["actualOverlap"] for r in runs),
                            failedReopen=sum(not r["exactReopen"] for r in runs),
                            failedDurable=sum(bool(r["missingBeforeReopen"]) for r in runs),
                            failedDrain=sum(bool(r["q"]["PendingCount"] or r["q"]["Failed"] or r["untrackedWrites"]) for r in runs))
                a.output.write_text(json.dumps(report,separators=(',',':')))
                print(order,i+1,arm,row['hits'],row['solved'],cold_owner.quant(row['owner']),flush=True)

if __name__=="__main__":main()
