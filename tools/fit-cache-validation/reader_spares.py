"""Compare one and two cached SQLite reader handles on verified public solver outputs (diagnostic only)."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from cold_owner import control_pages, quant
import identity

HERE=Path(__file__).resolve().parent
BASE="bb484c5c511eb3c5daf34ce7e34e992861171f1e"
FILES=("FitCacheDatabaseV2","FitSqlite","FitDiskStorage","FitPayloadCodecV2","FitGeometryEncoding")


def change(src, old, new):
    if src.count(old)!=1:
        raise ValueError(f"Unexpected source for {old}")
    return src.replace(old,new)


def variant_source(name,src,spares):
    if name=="FitSqlite":
        src=change(src,"            Check(status);","            Check(status);\n            Interlocked.Increment(ref ReaderSpareChecks.Opens);")
        src=change(src,"{ api.Close(db);","{ Interlocked.Increment(ref ReaderSpareChecks.Closes); api.Close(db);")
    if name=="FitCacheDatabaseV2" and spares==2:
        src=change(src,"    FitSqlite? idleReader;","    FitSqlite? idleReader,secondReader;")
        src=change(src,"db = idleReader; idleReader = null;","db = idleReader; idleReader = secondReader; secondReader = null;")
        src=change(src,"if (idleReader == null) {\n                    idleReader = db;",
            "if (secondReader == null) {\n                    secondReader = idleReader; idleReader = db;")
        src=change(src,"FitSqlite? db;\n        lock (readerGate) {\n            long delay","FitSqlite? db, other;\n        lock (readerGate) {\n            long delay")
        src=change(src,"db = idleReader;\n            idleReader = null;","db = idleReader; other = secondReader; idleReader = secondReader = null;")
        src=change(src,"        db?.Dispose();\n    }","        db?.Dispose(); other?.Dispose();\n    }")
    return src


def build(a):
    major=int(subprocess.check_output([a.dotnet,"--version"],text=True).split(".")[0])
    for spares in (1,2):
        root=a.work/str(spares);root.mkdir(parents=True)
        proj=root/"Runner.csproj"
        proj.write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net{major}.0</TargetFramework>'
            '<OutputType>Exe</OutputType><ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable></PropertyGroup></Project>')
        (root/"NuGet.Config").write_text('<configuration><packageSources><clear/></packageSources></configuration>')
        shutil.copy2(HERE/"ReaderSpareChecks.cs",root)
        for name in FILES:
            src=subprocess.check_output(["git","-C",a.core,"show",BASE+":SharedCore/Source/"+name+".cs"],text=True)
            src=variant_source(name,src,spares)
            (root/(name+".cs")).write_text(src)
        identity.compile_project(a.dotnet,proj)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("core","work","source","manifest","output"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--build-only",action="store_true");p.add_argument("--reuse-build",action="store_true");a=p.parse_args()
    if not a.reuse_build: build(a)
    if a.build_only:return
    source=a.source.resolve(strict=True);wal=Path(str(source)+"-wal")
    if wal.is_file() and wal.stat().st_size:raise ValueError("Need closed, checkpointed solver corpus")
    install=a.work/"install";install.mkdir()
    f=install/"fits.sqlite3";shutil.copyfile(source,f)
    sha=lambda path:hashlib.file_digest(path.open("rb"),"sha256").hexdigest()
    before=(sha(f),f.stat().st_mtime_ns)
    rows=[]
    for rep in range(a.repeats):
        for order,arms in [("AB",(1,2)),("BA",(2,1))]:
            for lanes in ((1,2) if rep%2==0 else (2,1)):
                for spares in arms:
                    exe,=(a.work/str(spares)/"bin"/"Release").glob("net*/Runner.dll")
                    pages=control_pages((install,),"warm")
                    if pages["error"] or pages["residentAfter"]!=pages["pages"]:raise ValueError(pages)
                    run=subprocess.run([a.dotnet,exe,install,a.manifest,str(lanes)],capture_output=True,text=True)
                    if run.returncode:raise RuntimeError(run.stdout+run.stderr)
                    row=json.loads(run.stdout);row.update(rep=rep+1,order=order,spares=spares,pages=pages)
                    rows.append(row)
    if (sha(f),f.stat().st_mtime_ns)!=before:raise ValueError("Reads changed the store")
    summary={}
    for lanes in (1,2):
        for s in (1,2):
            group=[r for r in rows if r["lanes"]==lanes and r["spares"]==s]
            summary[f"{lanes}-workers/{s}-spares"]={"workerReadMs":quant([v for r in group for v in r["ms"]]),
                "readAndDecodeMs":quant([v for r in group for v in r["decoded"]]),
                "nativeOpens":[r["opens"] for r in group],"peakRssBytes":quant([r["peakRss"] for r in group])}
    a.output.write_text(json.dumps(dict(baseline=BASE,databaseSha256=before[0],manifestSha256=sha(a.manifest),
        build={str(i):sha(next((a.work/str(i)/"bin"/"Release").glob("net*/Runner.dll"))) for i in (1,2)},
        gate="Fresh process per run, warm file pages, parallel workers start together, no renderer or background writer.",
        summary=summary,runs=rows),separators=(",",":"))+"\n")


if __name__=="__main__":main()
