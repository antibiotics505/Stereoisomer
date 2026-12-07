"""Four falsifiable pilot preflight/correctness controls on separate disposable kit copies."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from native_pilot import digest


def run(a, tmp, name):
    kit=tmp/"kit"
    shutil.copytree(a.kit,kit)
    index=json.loads((kit/"quick-kit.json").read_text())
    platform="windows" if sys.platform=="win32" else "linux"
    expected={"platform":"does not match native OS","payload":"Kit hash mismatch",
              "history":"Wrong receipt, signature, or ordered history","layout":"Unexpected backend"}
    if name=="platform":
        platform="linux" if platform=="windows" else "windows"
    elif name=="payload":
        blob=next((kit/"cases/blobs").iterdir())
        blob.write_bytes(blob.read_bytes()+b"X")
    elif name=="history":
        path=kit/"cases/cases.json";cases=json.loads(path.read_text())
        row=next(c for c in cases if len(c["history"])>=2)
        row["history"][0],row["history"][1]=row["history"][1],row["history"][0]
        path.write_text(json.dumps(cases))
        index["files"]["cases/cases.json"]=digest(path)
    elif name=="layout":
        path=Path("ClothingFitCache59/fits.sqlite3")
        shutil.copyfile(kit/"seeds/V4"/path,kit/"seeds/V5"/path)
        index["files"][(Path("seeds/V5")/path).as_posix()]=digest(kit/"seeds/V5"/path)
    (kit/"quick-kit.json").write_text(json.dumps(index))
    proc=subprocess.run([sys.executable,kit/"quick_native.py","--platform",platform,"--work",tmp/"out",
                         "--dotnet",a.dotnet],text=True,capture_output=True)
    if proc.returncode==0 or expected[name] not in proc.stdout+proc.stderr or (tmp/"out/summary.json").exists():
        raise RuntimeError("Control did not distinguish "+name+"\n"+(proc.stdout+proc.stderr)[-1200:])
    return {"control":name,"returnCode":proc.returncode,"expected":expected[name],"summaryWritten":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kit",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--dotnet",default="dotnet")
    a=p.parse_args()
    results=[]
    for name in ("platform","payload","history","layout"):
        with tempfile.TemporaryDirectory() as t:results.append(run(a,Path(t),name))
    platform="windows" if sys.platform=="win32" else "linux"
    for action in ("address-audit","address-control"):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"install";shutil.copytree(a.kit/"seeds/V4",root)
            proc=subprocess.run([a.dotnet,a.kit/"candidate/Runner.dll",action,root,a.kit/"cases",platform],
                                text=True,capture_output=True)
            expected=action=="address-audit"
            if (proc.returncode==0)!=expected or (not expected and "Pre-hashed timed slot" not in proc.stderr+proc.stdout):
                raise RuntimeError("Address-cache audit failed: "+proc.stderr)
            results.append({"control":action,"returnCode":proc.returncode,"expectedSuccess":expected})
    a.output.write_text(json.dumps(results,indent=2))


if __name__=="__main__":
    main()
