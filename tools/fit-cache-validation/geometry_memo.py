"""Use the actual geometry writer; compare routing through its per-store memo with a one-line bypass."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from geometry_layout import build_runner


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("core","corpus","output"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--rows",type=int,default=96)
    args=p.parse_args()
    if args.rows<1:p.error("Use at least one write")
    manifest=json.loads((args.corpus/"manifest.json").read_text())
    row=max((r for r in manifest["rows"] if r["format"]==15 and r["changedVertices"]>0),key=lambda r:r["vertices"])
    out=dict(row=row["id"],vertices=row["vertices"],source={},trials=[])
    def execute(variant,case,directory):
        cmd=[args.dotnet,runners[variant],case,args.corpus/row["body"],args.corpus/row["source"],directory,str(args.rows)]
        return json.loads(subprocess.check_output(cmd,text=True))
    with tempfile.TemporaryDirectory(prefix="fit-geometry-memo-") as tmp:
        root=Path(tmp);runners={}
        for variant in ("bypassed","candidate"):
            src=root/variant;src.mkdir()
            runners[variant]=build_runner(src,args.core,args.dotnet,"GeometryMemoChecks.cs",out["source"],variant=="bypassed")
        out["functional"]=execute("candidate","check",root/"functional")
        for order,variants in (("forward",("bypassed","candidate")),("reverse",("candidate","bypassed"))):
            for variant in variants:
                for mode in ("same","basis"):
                    run=execute(variant,mode,root/(order+variant+mode))
                    out["trials"].append(dict(variant=variant,order=order,**run))
            args.output.write_text(json.dumps(out,indent=2)+"\n")


if __name__=="__main__":main()
