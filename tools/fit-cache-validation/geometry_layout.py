"""Compare physical storage layouts for the exported synthetic public fit corpus; requires .NET and SQLite dbstat."""
import argparse
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile

from inspect_store import allocated_bytes

HERE = Path(__file__).resolve().parent


def metadata(source, dest):
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        def wire(b):
            return None if b is None else base64.b64encode(b).decode("ascii")
        records={a[1:].hex().upper():dict(receipt=wire(r),history=wire(h)) for a,r,h in
                 db.execute("SELECT f.addr,f.receipt,d.data FROM fits f LEFT JOIN payloads d ON d.id=f.h")}
        records["recent"]=wire(db.execute("SELECT recent FROM state").fetchone()[0])
    dest.write_text(json.dumps(records))


def describe(path):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()!=("ok",):
            raise ValueError("SQLite integrity check failed")
        return dict(logical=path.stat().st_size,allocated=allocated_bytes(path,path.stat()),
                    tables={n:dict(bytes=b,payload=p) for n,b,p in db.execute(
                        "SELECT name,sum(pgsize),sum(payload) FROM dbstat GROUP BY name")},
                    records=db.execute("SELECT count(*) FROM fits").fetchone()[0],
                    objects=db.execute("SELECT count(*) FROM objects").fetchone()[0],
                    encodedBytes=db.execute("SELECT sum(length(data)) FROM payloads").fetchone()[0])


def counterfactual(original,out,mode,fragments):
    # Measure the same headers, keys, receipt histories and safety stamps in actual SQLite pages.
    # These are disposable layout models. Only the production cases above are executable V2 stores.
    with closing(sqlite3.connect(original.as_uri()+"?mode=ro&immutable=1",uri=True)) as src, closing(sqlite3.connect(out)) as db:
        db.execute("PRAGMA auto_vacuum=FULL")
        for (ddl,) in src.execute("SELECT sql FROM sqlite_master WHERE type='table' ORDER BY rootpage"):
            db.execute(ddl if mode=="rebuiltV2" else ddl.replace("hash BLOB NOT NULL UNIQUE","hash BLOB NOT NULL"))
        index="objects(substr(hash,1,8))" if mode=="shortIndex" else "objects(hash)"
        if mode!="rebuiltV2":db.execute("CREATE INDEX object_lookup ON "+index)
        db.execute("INSERT INTO state VALUES(?,?,?,?)",src.execute("SELECT * FROM state").fetchone())
        objects={i:(h,d) for i,h,d in src.execute("SELECT o.id,o.hash,p.data FROM objects o JOIN payloads p ON p.id=o.id")}
        saved={}; count=0
        if mode.startswith("chunk"):
            mapped=json.loads((fragments/"chunks.json").read_text())
            db.execute("CREATE TABLE fragments(p INTEGER,seq INTEGER,c INTEGER,PRIMARY KEY(p,seq)) WITHOUT ROWID")
        def put(h,d,share=True):
            nonlocal count
            if share and h in saved:
                i=saved[h];db.execute("UPDATE objects SET refs=refs+1 WHERE id=?",(i,));return i
            count+=1; i=count
            if share: saved[h]=i
            db.execute("INSERT INTO objects VALUES(?,?,1)",(i,h))
            db.execute("INSERT INTO payloads VALUES(?,?)",(i,d))
            return i
        for row in src.execute("SELECT addr,k,fmt,p,b,receipt,stamp,h FROM fits ORDER BY addr"):
            addr,key,fmt,p,b,receipt,stamp,h=row
            def ref(i,role):
                geometry=role!="history"
                if mode.startswith("chunk") and geometry:
                    record=mapped[addr[1:].hex().upper()]
                    if role=="basis":
                        value=(fragments/record["basis"]).read_bytes()
                        return put(hashlib.sha256(value).digest(),value)
                    manifest=b"C"+bytes.fromhex(record["digest"])+record["length"].to_bytes(4,"little")
                    key=hashlib.sha256(manifest).digest()
                    previous=saved.get(key)
                    owner=put(key,manifest)
                    if previous is None:
                        for seq,chunk in enumerate(record["chunks"]):
                            piece=(fragments/chunk).read_bytes()
                            if hashlib.sha256(piece).hexdigest().upper()!=chunk:
                                raise ValueError("Fragment content mismatch")
                            fid=put(bytes.fromhex(chunk),piece)
                            db.execute("INSERT INTO fragments VALUES(?,?,?)",(owner,seq,fid))
                    return owner
                if i is None:return None
                digest,packet=objects[i]
                return put(digest,packet,not (geometry and mode=="unshared"))
            db.execute("INSERT INTO fits VALUES(?,?,?,?,?,?,?,?)",
                       (addr,key,fmt,ref(p,"data"),ref(b,"basis"),receipt,stamp,ref(h,"history")))
        refs=db.execute("SELECT sum(refs) FROM objects").fetchone()[0]
        expected=db.execute("SELECT count(p)+count(b)+count(h) FROM fits").fetchone()[0]
        if mode.startswith("chunk"):
            expected+=db.execute("SELECT count(*) FROM fragments").fetchone()[0]
        if refs!=expected:raise ValueError("Model refcount mismatch")
        db.commit()


def build_runner(src,core,dotnet,program,hashes,bypass_memo=False):
    for n in ("FitDiskStorage","FitSqlite","FitCacheDatabaseV2","FitPayloadCodecV2","FitGeometryEncoding"):
        path=core/"SharedCore"/"Source"/(n+".cs")
        shutil.copyfile(path,src/path.name);hashes[path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
    shutil.copyfile(HERE/program,src/program)
    if bypass_memo:
        path=src/"FitCacheDatabaseV2.cs"
        text=path.read_text();marker="format,GeometryForWrite(payload,source),"
        if text.count(marker)!=1:raise ValueError("Geometry plan entry changed")
        path.write_text(text.replace(marker,"format,FitPayloadCodecV2.GeometryPackets.Create(payload,source),"))
    major=subprocess.check_output([dotnet,"--version"],text=True).split(".")[0];target="net"+major+".0"
    (src/"Runner.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType>'+
        '<TargetFramework>'+target+'</TargetFramework><ImplicitUsings>enable</ImplicitUsings>'+
        '<Nullable>enable</Nullable></PropertyGroup></Project>')
    (src/"NuGet.Config").write_text("<configuration><packageSources><clear/></packageSources></configuration>")
    subprocess.run([dotnet,"build",src/"Runner.csproj","-c","Release","-v","quiet","-p:UseSharedCompilation=false"],check=True)
    return src/"bin/Release"/target/"Runner.dll"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core",type=Path,required=True)
    parser.add_argument("--corpus",type=Path,required=True,help="Directory produced by storage_corpus.py")
    parser.add_argument("--dotnet",default="dotnet")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    corpus=args.corpus.resolve();manifest=corpus/"manifest.json";baseline,=(corpus/"install").rglob("fits.sqlite3")
    hashes={}
    with tempfile.TemporaryDirectory(prefix="fit-geometry-layout-") as t:
        root=Path(t);src=root/"src";src.mkdir()
        exe=build_runner(src,args.core,args.dotnet,"GeometryLayout.cs",hashes)
        metadata(baseline,root/"metadata.json")
        result=dict(source=hashes,manifestHash=hashlib.sha256(manifest.read_bytes()).hexdigest(),production={},experimental={})
        for mode in ("old","new","mixedWithoutLookup","mixed","upgradeWithoutLookup","upgrade"):
            subprocess.run([args.dotnet,exe,manifest,root/mode,root/"metadata.json",mode],check=True)
            result["production"][mode]=describe(root/mode/"fits.sqlite3")
            # Independently re-publish each identical raw fit. A verified old encoding at the
            # same key/address must survive even if equivalent compact objects also exist.
            copy=root/(mode+"-replay");shutil.copytree(root/mode,copy)
            with closing(sqlite3.connect(copy/"fits.sqlite3")) as check:
                check.execute("CREATE TABLE observed_writes(t TEXT)")
                for table in ("fits","objects","payloads"):
                    for event in ("INSERT","UPDATE","DELETE"):
                        check.execute(f"CREATE TRIGGER watch_{table}_{event} AFTER {event} ON {table} "
                                      f"BEGIN INSERT INTO observed_writes VALUES('{table}'); END")
                check.commit()
            subprocess.run([args.dotnet,exe,manifest,copy,root/"metadata.json","replay"],check=True)
            with closing(sqlite3.connect(copy/"fits.sqlite3")) as check:
                writes=check.execute("SELECT count(*) FROM observed_writes").fetchone()[0]
            result["production"][mode]["replayDataWrites"]=writes
            if writes:
                raise ValueError(f"Equivalent fit replay issued {writes} row/object writes ({mode})")

        for mode in ("rebuiltV2","unshared","shortIndex","chunk256","chunk1024","chunk4096","chunk16384"):
            path=root/(mode+".sqlite3")
            fragments=root/(mode+"-blobs")
            if mode.startswith("chunk"):
                subprocess.run([args.dotnet,exe,manifest,fragments,root/"metadata.json",mode],check=True)
            counterfactual(root/"old"/"fits.sqlite3",path,mode,fragments)
            result["experimental"][mode]=describe(path)
        args.output.write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":main()
