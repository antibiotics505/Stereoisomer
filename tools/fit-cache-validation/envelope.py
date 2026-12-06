"""Measure the actual public GarmentEnvelope59 and soft fitter with a synthetic contact mesh."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile

import frames
import run


def substitute(body, old, new):
    if body.count(old) != 1:
        raise RuntimeError("Frame fixture no longer matches the supplemental test: " + old[:72])
    return body.replace(old, new)


def executable(args, tmp, name):
    baseline, previous = name == "uat", name == "previous"
    exe = run.build(args, tmp, baseline=baseline, previous=previous, frames=True)
    src = tmp / ("src-baseline" if baseline else "src-previous" if previous else "src-candidate")
    path = "Source/GarmentEnvelope59.cs"
    if baseline or previous:
        ref = run.BASE_CALLER if baseline else run.PREV_CALLER
        envelope = subprocess.check_output(["git", "-C", str(args.caller), "show", f"{ref}:{path}"])
    else:
        envelope = (args.caller / path).read_bytes()
    # The complete production file, including the unused tail class, is copied byte for byte.
    (src / "GarmentEnvelope59.cs").write_bytes(envelope)
    fixture = src / "GameFixture.cs"
    code = fixture.read_text()
    start = code.index("    sealed class GarmentEnvelope59 {")
    end = code.index("    static class ApparelAssetRows59", start)
    code = code[:start] + code[end:]
    code = substitute(code, "public IReadOnlyList<int[]> Topology => new[]{mesh.triangles};",
                      "int[][]? topology; public int[][] Topology => topology ??= new[]{mesh.triangles};")
    code = substitute(code, "public readonly record struct Vector2(float x,float y);", """
    public readonly record struct Vector2(float x,float y) {
        public float magnitude => MathF.Sqrt(x*x+y*y);
        public static Vector2 operator -(Vector2 a,Vector2 b)=>new(a.x-b.x,a.y-b.y);
    }
    public static class Mathf { public static float Lerp(float a,float b,float t)=>a+(b-a)*Math.Clamp(t,0f,1f); }
    // These declarations only type-check the unused tail chain in the same source file.
    public struct Quaternion {
        public static Quaternion FromToRotation(Vector3 a,Vector3 b)=>throw new NotSupportedException();
    }
    public struct Matrix4x4 {
        public Vector3 MultiplyPoint3x4(Vector3 v)=>throw new NotSupportedException();
        public static Matrix4x4 Translate(Vector3 v)=>throw new NotSupportedException();
        public static Matrix4x4 Rotate(Quaternion q)=>throw new NotSupportedException();
        public static Matrix4x4 operator *(Matrix4x4 a,Matrix4x4 b)=>throw new NotSupportedException();
    }""")
    code = substitute(code, "public static Vector3 zero => default;", """public static Vector3 zero => default;
        public static Vector3 operator -(Vector3 a)=>new(-a.x,-a.y,-a.z);""")
    code = substitute(code, "triangles=Enumerable.Range(0,p.Length-p.Length%3).ToArray()", "triangles=RingTopology(p.Length)")
    code = substitute(code, "        public Part(Part source,", """        static int[] RingTopology(int vertices){
            const int sides=16;
            if(vertices<3*sides||vertices%sides!=0)throw new ArgumentOutOfRangeException(nameof(vertices));
            var indices=new List<int>();
            for(int h=0;h<vertices/sides-1;h++)
                for(int j=0;j<sides;j++){
                    int a=h*sides+j,b=h*sides+(j+1)%sides;
                    indices.AddRange(new[]{a,b,a+sides,b,b+sides,a+sides});
                }
            return indices.ToArray();
        }
        public Part(Part source,""")
    fixture.write_text(code)

    perf = src / "FramePerf.cs"
    body = substitute(perf.read_text(), "p[i]=n[i]*radius+V.up*((float)(i/16)/Math.Max(1,(vertices+15)/16-1));", """
            float h=(float)(i/16)/(vertices/16-1);
            float r=radius*(1+.035f*MathF.Sin(MathF.PI*h)+.017f*MathF.Cos(3*a+h));
            p[i]=new V(1.05f*r*n[i].x,h,.96f*r*n[i].z);""")
    body = substitute(body, "mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,",
                      "mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,"
                      "actualEnvelopeBuilds=GarmentEnvelope59.Builds,"
                      "actualEnvelopeBuildMsSum=GarmentEnvelope59.BuildMilliseconds,")
    perf.write_text(body)
    proc = subprocess.run([args.dotnet, "build", str(src / "Runner.csproj"), "-c", "Release",
                           "-v", "quiet", "-p:UseSharedCompilation=false"],
                          text=True, capture_output=True)
    if proc.returncode:
        raise RuntimeError(proc.stdout + proc.stderr)
    return exe, hashlib.sha256(envelope).hexdigest(), hashlib.sha256(exe.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--caller", type=Path, required=True)
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--rows", type=int, default=32)
    parser.add_argument("--vertices", type=int, default=256)
    parser.add_argument("--period-ms", type=int, default=8)
    parser.add_argument("--burst", type=int, default=8)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 1 <= args.rows <= 512 or args.vertices < 48 or args.vertices % 16 or min(args.repeats,args.period_ms,args.burst) < 1:
        parser.error("Use 1–512 rows and at least three whole 16-vertex rings")
    geometry = None
    results = {}
    os.environ["FIT_FRAME_TRACE"] = "1"
    with tempfile.TemporaryDirectory(prefix="fit-public-envelope-") as temp:
        tmp = Path(temp)
        built = {name: executable(args,tmp,name) for name in ("uat","previous","candidate")}
        for trial in range(args.repeats):
            variants = list(built)
            rotate = trial % len(variants)
            for name in variants[rotate:] + variants[:rotate]:
                exe, source_sha, runner_sha = built[name]
                where = run.roots(tmp, f"{name}-{trial}")
                rows = {}
                for phase in ("emptyStore", "freshProcessReopen"):
                    row = frames.process(args, exe, "sheet-contact", where)
                    expected_hits = args.rows if phase == "freshProcessReopen" else 0
                    if not (row["count"] == args.rows and row["changedVertices"] > 0 and
                            row["diskHits"] == expected_hits and row["committedThisPhase"] == args.rows - expected_hits and
                            row["untrackedSheetWrites"] == 0 and row["actualEnvelopeBuilds"] >= args.rows):
                        raise RuntimeError(f"{name}/{phase}: wrong contact geometry, persistence or envelope count: "
                                           f"{row['count']}, {row['changedVertices']}, {row['diskHits']}, {row['actualEnvelopeBuilds']}")
                    if geometry is not None and geometry != row["digest"]:
                        raise RuntimeError(f"float32 geometry mismatch: {name}/{phase}")
                    geometry = row["digest"]
                    row["disk"] = run.disk(where)
                    rows[phase] = row
                results.setdefault(name, {"envelopeSourceSha256":source_sha, "testExecutableSha256":runner_sha, "trials":[]})["trials"].append(rows)
        report = {"fixture":"Public GarmentEnvelope59 + SoftLayerContact, ring-mesh contact",
                  "runner":"instrumented public sheet entry, .NET vector/mesh stand-ins, no RimWorld frames or native mesh upload",
                  "platform":platform.platform(), "sdk":run.command([args.dotnet,"--version"],stdout=subprocess.PIPE).stdout.strip(),
                  "inputs":{"rows":args.rows,"vertices":args.vertices,"sectors":16,"triangles":2*(args.vertices-16),
                            "contactBodyScale":1.008,"arrivalBurst":args.burst,"periodMs":args.period_ms,"repeats":args.repeats},
                  "revisions":{"uat":[run.BASE_CORE,run.BASE_CALLER],"previous":[run.PREV_CORE,run.PREV_CALLER],
                               "candidate":"provided working-tree sources at build time"},
                  "geometryDigest":geometry,"results":results}
        data = json.dumps(report, indent=2) + "\n"
        if args.output:
            args.output.write_text(data)
        else:
            print(data)


if __name__ == "__main__":
    main()
