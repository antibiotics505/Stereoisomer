"""Run paired published contact solvers with the same engine identity and compare every result."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import envelope
import metadata_replay
import provider_ab
import rigid
import storage_corpus


def compare(root, label):
    a,b=(root/v/label for v in ("prior","candidate"))
    hashes={}
    count=0
    for file in ("sheets.jsonl","panels.jsonl","rejections.txt"):
        data=(a/file).read_bytes()
        if data!=(b/file).read_bytes():
            raise ValueError(f"{label} changed {file}")
        hashes[file]=hashlib.sha256(data).hexdigest()
        if file.endswith(".jsonl"):
            count+=len(data.splitlines())
    first={p.name for p in (a/"blobs").glob("*.bin")}
    if first!={p.name for p in (b/"blobs").glob("*.bin")}:
        raise ValueError("Content address set changed")
    for name in first:
        x=(a/"blobs"/name).read_bytes()
        if hashlib.sha256(x).hexdigest().upper()+".bin"!=name or x!=(b/"blobs"/name).read_bytes():
            raise ValueError("Mesh bytes changed")
    return dict(successfulFits=count,uniqueSourceResultOrBodyFiles=len(first),identicalBytes=True,
                rejectionLines=len((a/"rejections.txt").read_text().splitlines()),transcripts=hashes)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for field in ("core","caller","output","work"):
        p.add_argument("--"+field,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--sweep",type=int,default=192)
    a=p.parse_args()
    if a.sweep<1:p.error("Choose a positive contour count per solver")
    a.work.mkdir(parents=True,exist_ok=True)
    a.core,a.caller=a.core.resolve(),a.caller.resolve()
    a.source_hashes={}
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp)
        prior=storage_corpus.pinned_args(a,stage,metadata_replay.CORE,metadata_replay.CALLER)
        sdk=subprocess.check_output([a.dotnet,"--version"],text=True).strip()
        marker=provider_ab.engine_marker(a.dotnet,stage,sdk.split(".")[0])
        for version,args in (("prior",prior),("candidate",a)):
            for label,entry,builder in (("soft","CorpusSheets",envelope.executable),
                                         ("rigid","CorpusRigid",rigid.stage)):
                d=stage/(version+"-"+label)
                d.mkdir()
                exe,*_=builder(args,d,"candidate")
                if entry=="CorpusSheets":
                    src=exe.parents[3]
                    (src/"IsoRim.dll").write_bytes(marker)
                    provider_ab.change(src/"GameFixture.cs","namespace IsoRim { public sealed class Api { } }","")
                    provider_ab.change(src/"Runner.csproj","</Project>",'<ItemGroup><Reference Include="IsoRim"><HintPath>IsoRim.dll</HintPath></Reference></ItemGroup></Project>')
                storage_corpus.build_entry(args,exe,entry)
                for sample,n in (("wardrobe",0),("contours",a.sweep)):
                    ds=a.work/version/sample
                    if label=="soft":ds.mkdir(parents=True)
                    subprocess.run([a.dotnet,exe,ds,"1",str(n)],check=True)
        report={label:compare(a.work,label) for label in ("wardrobe","contours")}
        a.output.write_text(json.dumps(dict(cohorts=report,contoursPerSolver=a.sweep,
            engineSha256=hashlib.sha256(marker).hexdigest(),sourceHashes={"prior":prior.source_hashes,"candidate":a.source_hashes}),indent=2)+"\n")


if __name__=="__main__":
    main()
