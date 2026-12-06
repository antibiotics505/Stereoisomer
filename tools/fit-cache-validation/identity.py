"""Rebuild only an isolated IsoRim marker, then vary one actual solver input at a fixed slot."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import tempfile
import uuid

import envelope
import rigid
from run import roots


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def compile_project(dotnet, project, *options):
    call = subprocess.run([dotnet, "build", project, "-c", "Release", "-v", "quiet",
                           "-p:UseSharedCompilation=false", *options], capture_output=True, text=True)
    if call.returncode:
        raise RuntimeError(call.stdout + call.stderr)


def make_markers(dotnet, tmp, sdk):
    src = tmp / "marker"
    src.mkdir()
    (src / "NuGet.Config").write_text("<configuration><packageSources><clear/></packageSources></configuration>")
    project = src / "IsoRim.csproj"
    project.write_text(f"""<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
      <TargetFramework>net{sdk}.0</TargetFramework><Deterministic>false</Deterministic>
      <DebugType>none</DebugType><DebugSymbols>false</DebugSymbols>
      </PropertyGroup></Project>""")
    (src / "Api.cs").write_text("namespace IsoRim; public sealed class Api { }")
    target = src / f"bin/Release/net{sdk}.0/IsoRim.dll"
    compile_project(dotnet, project)
    first = target.read_bytes()
    compile_project(dotnet, project, "-t:Rebuild")
    second = bytearray(target.read_bytes())
    # A nondeterministic build also timestamps its PE header. Hold that unrelated
    # field constant and later verify *all* bytes outside the observed MVID match.
    offset = struct.unpack_from("<I", first, 0x3c)[0]
    if first[offset:offset+4] != b"PE\0\0" or second[offset:offset+4] != b"PE\0\0":
        raise ValueError("Unexpected PE headers")
    timestamp_changed = first[offset+8:offset+12] != second[offset+8:offset+12]
    second[offset+8:offset+12] = first[offset+8:offset+12]
    return {"A": first, "B": bytes(second)}, timestamp_changed


def dump_text(path, old, new):
    path.write_text(envelope.substitute(path.read_text(), old, new))


def prepare(args, tmp, kind, marker):
    tmp.mkdir()
    if kind == "sheet":
        exe, *_ = envelope.executable(args, tmp, "candidate")
    else:
        exe, _ = rigid.stage(args, tmp, "candidate")
    src = exe.parents[3]
    if kind == "sheet":
        dump_text(src / "GameFixture.cs", "namespace IsoRim { public sealed class Api { } }", "")
        p = src / "FramePerf.cs"
        dump_text(p, "contact?1.008f:.5f", 'contact?(Environment.GetEnvironmentVariable("FIT_CHANGE_SUPPORT")=="1"?1.025f:1.008f):.5f')
        # Write the exact producer's float stream after timing, before its output arrays are freed.
        dump_text(p, "PartBits(s.Item1);PartBits(s.Item2);",
                  'PartBits(s.Item1);PartBits(s.Item2);'
                  'using(var f=File.Open(Environment.GetEnvironmentVariable("FIT_BITS")!,FileMode.Append))'
                  'f.Write(ms.GetBuffer(),0,checked((int)ms.Length));')
        dump_text(p, "string mode=args[0];",
                  'string mode=args[0]; if(mode=="marker"){Console.WriteLine(FitEngineIdentity59.Text);return 0;}')
    else:
        # Stage the exact game-side engine discriminator with the detached rigid worker.
        production = (args.caller / "Source/ClothingFitCache59.cs").read_text()
        (src / "EngineIdentity.cs").write_text("namespace RatkinFacePlaybackTest;\n" +
                    production[production.index("internal static class FitEngineIdentity59 {"):])
        p = src / "RigidChecks.cs"
        dump_text(p, 'string phase=argv[2];',
                  'if(argv[0]=="marker"){Console.WriteLine(FitEngineIdentity59.Text);return;} string phase=argv[2];')
        dump_text(p, '"fixture-engine",JsonSerializer.Serialize(policy)', 'FitEngineIdentity59.Text,JsonSerializer.Serialize(policy)')
        dump_text(p, '.13f+i*.0005f', '(Environment.GetEnvironmentVariable("FIT_CHANGE_SUPPORT")=="1"?.151f:.13f)+i*.0005f')
        dump_text(p, "if(minMove<.02f)", 'File.WriteAllBytes(Environment.GetEnvironmentVariable("FIT_BITS")!,bytes.ToArray());\n        if(minMove<.02f)')
    (src / "IsoRim.dll").write_bytes(marker)
    project = src / "Runner.csproj"
    dump_text(project, "</Project>", '<ItemGroup><Reference Include="IsoRim"><HintPath>IsoRim.dll</HintPath>'
              '<Private>true</Private></Reference></ItemGroup></Project>')
    compile_project(args.dotnet, project, "--no-restore")
    return exe


def catalogue(where):
    files = list(where[0].rglob("fits.sqlite3"))
    if not files:
        return {}
    with sqlite3.connect(files[0].resolve().as_uri()+"?mode=ro&immutable=1", uri=True) as con:
        return {addr: (key, payload) for addr, key, payload in con.execute(
            "SELECT hex(f.addr),hex(f.k),hex(o.hash) FROM fits f JOIN objects o ON o.id=f.p")}


def run_case(args, root, kind, markers):
    exe = prepare(args, root, kind, markers["A"])
    fixed_runner = digest(exe.read_bytes())
    observed = {}
    for name, data in markers.items():
        (exe.parent / "IsoRim.dll").write_bytes(data)
        observed[name] = uuid.UUID(subprocess.check_output([args.dotnet, exe, "marker"], text=True).strip())
    pos = markers["A"].find(observed["A"].bytes_le)
    if (pos < 0 or observed["A"] == observed["B"] or markers["A"].count(observed["A"].bytes_le) != 1 or
            markers["B"] != markers["A"][:pos] + observed["B"].bytes_le + markers["A"][pos+16:]):
        raise ValueError("Pair differs outside the actually loaded module MVID")

    records = {}
    outputs = {}
    live = roots(root, "persistent")
    def visit(name, which, changed, expected_hits, where):
        (exe.parent / "IsoRim.dll").write_bytes(markers[which])
        before = catalogue(where)
        bits = root / (name + ".bin")
        env = dict(os.environ, FIT_BITS=str(bits), FIT_CHANGE_SUPPORT=str(int(changed)))
        if kind == "sheet":
            cmd = ["sheet-contact", *where, args.rows, 256, 8, 4]
        else:
            cmd = [*where, "disk" if expected_hits else "cold", args.rows, 10, 4]
        cp = subprocess.run([str(v) for v in (args.dotnet, exe, *cmd)], env=env, text=True,
                            capture_output=True, timeout=120)
        if cp.returncode:
            raise RuntimeError(f"{kind}/{name}: {cp.stderr}\n{cp.stdout}")
        row = json.loads(cp.stdout.strip().splitlines()[-1])
        hits = row["diskHits"]
        assert hits == expected_hits and (row["committedThisPhase"] if kind=="sheet" else row["newRecords"]) == args.rows - hits
        after = catalogue(where)
        assert len(after) == args.rows and (not before or after.keys() == before.keys())
        same_key = sum(old[0] == after[k][0] for k,old in before.items())
        assert same_key == hits
        value = bits.read_bytes()
        assert len(value) == args.rows * (256 * 24 if kind=="sheet" else 200 * 24 + 4)
        outputs[name] = value
        records[name] = dict(engineMvid=str(observed[which]),changedSupport=changed,rowsPresentBefore=len(before),
            sameExactKeysBefore=same_key,verifiedDiskHits=hits,successfulPublications=args.rows-hits,
            samePayloadHashAsBefore=sum(old[1] == after[k][1] for k,old in before.items()),
            solvedOutputBytes=len(value),outputSha256=digest(value),rowsAfter=len(after))
    visit("first", "A", False, 0, live)
    visit("sameBuild", "A", False, args.rows, live)
    visit("mvidOnly", "B", False, 0, live)
    visit("recompiledReopen", "B", False, args.rows, live)
    visit("changedSupport", "B", True, 0, live)
    visit("changedReopen", "B", True, args.rows, live)
    visit("independentChangedSolve", "B", True, 0, roots(root, "freshOracle"))
    for key in ("sameBuild","mvidOnly","recompiledReopen"):
        assert outputs[key] == outputs["first"], (kind,key)
    assert outputs["changedSupport"] != outputs["first"]
    assert outputs["changedSupport"] == outputs["changedReopen"] == outputs["independentChangedSolve"]
    stride = len(outputs["first"]) // args.rows
    changed_rows = sum(outputs["first"][i:i+stride] != outputs["changedSupport"][i:i+stride]
                       for i in range(0,len(outputs["first"]),stride))
    assert changed_rows == args.rows
    return dict(runnerSha256=fixed_runner,engineMvidByteOffset=pos,changedInputDifferentRows=changed_rows,
        mvidOnlyRecomputedBytesEqual=True,changedReopenEqualsIndependentColdSolve=True,phases=records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",type=Path,required=True)
    p.add_argument("--caller",type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet")
    p.add_argument("--rows",type=int,default=8,choices=range(1,25))
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    sdk=subprocess.check_output([a.dotnet,"--version"],text=True).strip()
    with tempfile.TemporaryDirectory(prefix="fit-engine-identity-") as d:
        tmp=Path(d)
        markers,normalized=make_markers(a.dotnet,tmp,sdk.split(".")[0])
        report=dict(sdk=sdk,rowsPerPath=a.rows,fixture="standalone managed IsoRim marker; real soft and rigid CPU paths, no game",
            normalizedCompilerTimestamp=normalized,markerSha256={k:digest(v) for k,v in markers.items()},
            compared="all output position/normal bytes, plus one prepared-envelope float per rigid row",
            paths={k:run_case(a,tmp/k,k,markers) for k in ("sheet","panel")})
    a.output.write_text(json.dumps(report,indent=2)+"\n")


if __name__ == "__main__":
    main()
