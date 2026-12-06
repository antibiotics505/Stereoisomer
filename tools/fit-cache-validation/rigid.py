"""Exercise the public panel kernel, real contact solver, prepared envelope and fit worker."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from run import BASE_CALLER, BASE_CORE, PREV_CALLER, PREV_CORE, build, git_text, roots

HERE = Path(__file__).resolve().parent


def stage(args, tmp, version):
    old, previous = version == "uat", version == "previous"
    cref, rref = (BASE_CORE, BASE_CALLER) if old else (PREV_CORE, PREV_CALLER)
    dll = build(args, tmp, old, previous=previous)
    src = dll.parents[3]

    def source(repo, ref, path):
        return git_text(repo, ref, path) if old or previous else (repo / path).read_text(encoding="utf8")

    for name in ("ReferencePanelKernel59.cs", "RigidPanelMath59.cs", "RigidClothingFit59.cs"):
        (src / name).write_text(source(args.caller, rref, "Source/" + name))
    (src / "RigidPanelContact.cs").write_text(source(args.core, cref, "SharedCore/Source/RigidPanelContact.cs"))
    # Select entire declarations. Neighbouring types depend on the game renderer and are not executed.
    contracts = source(args.core, cref, "SharedCore/Source/BehaviorContractsV1.cs")
    method = contracts.index("        FitRigid(")
    method = contracts.rindex("    public static (", 0, method)
    diagnostic = contracts.index("public readonly struct RigidPoseDiagnosticV1")
    body = contracts[method:contracts.index("\n}", method)+2]
    stamp = contracts[diagnostic:contracts.index("\n}", diagnostic)+2]
    (src / "RigidFacade.cs").write_text("using UnityEngine; using System.Text.Json.Serialization;\n" +
        "namespace SharedFigureRuntime.Contracts;\npublic static class ApparelContactV1 {\n" + body + "\n" + stamp + "\n")
    envelope = source(args.caller, rref, "Source/GarmentEnvelope59.cs")
    (src / "GarmentEnvelope59.cs").write_text(envelope[:envelope.index("// Small constrained chain.")])
    adapter = source(args.caller, rref, "Source/ReferenceAdapter59.cs")
    (src / "PreparePanel.cs").write_text("using RatkinFacePlaybackTest.ClothingCache;\nnamespace RatkinFacePlaybackTest;\n" +
        adapter[adapter.index("internal sealed record PanelFitEnvelope59"):])
    shutil.copy2(HERE / "RigidChecks.cs", src)
    cfg = src / "Runner.csproj"
    cfg.write_text(cfg.read_text().replace("<StartupObject>Program<", "<StartupObject>RigidChecks<"))
    cmd = [args.dotnet, "build", "-c", "Release", cfg, "--no-restore", "-v", "quiet"]
    proc = subprocess.run(cmd, text=True, capture_output=True)
    if proc.returncode:
        raise RuntimeError(proc.stdout + proc.stderr)
    fingerprint = hashlib.sha256()
    for f in sorted(src.glob("*.cs")):
        if f.name in {"Runner.cs","Program.cs"} or f.name.endswith("Checks.cs") or f.name == "PackShim.cs":
            continue
        fingerprint.update(f.name.encode() + b"\0")
        fingerprint.update(hashlib.sha256(f.read_bytes()).digest())
    return dll, fingerprint.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--core", type=Path, default=HERE.parents[1])
    ap.add_argument("--caller", type=Path, required=True)
    ap.add_argument("--dotnet", default="dotnet")
    ap.add_argument("--rows", type=int, default=12, choices=range(1,25))
    ap.add_argument("--grid", type=int, default=10, choices=range(2,33))
    ap.add_argument("--period-ms", type=float, default=4)
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    if not 0 < args.period_ms <= 16:
        ap.error("invalid owner frame interval")
    with tempfile.TemporaryDirectory(prefix="rigid-fit-worker-") as root:
        tmp = Path(root)
        binaries = {version: stage(args, tmp, version) for version in ("uat", "previous", "candidate")}
        out = measure(args,tmp,binaries)
    text = json.dumps(out,indent=2)
    if args.output:
        args.output.write_text(text+"\n")
    print(text)


def measure(args, tmp, binaries):
    result, digests, fingerprints = {}, set(), {}
    for version, (dll, fingerprint) in binaries.items():
        fingerprints[version] = fingerprint
        result[version] = {}
        dirs = roots(tmp, version)
        for phase in ("cold", "disk"):
            cmd = [str(v) for v in (args.dotnet, dll, *dirs, phase, args.rows, args.grid, args.period_ms)]
            p = subprocess.run(cmd, text=True, capture_output=True, timeout=45)
            if p.returncode:
                raise RuntimeError(f"{version}/{phase}: {p.stderr}\n{p.stdout}")
            row = json.loads(p.stdout.strip().splitlines()[-1])
            digests.add(row["digest"])
            result[version][phase] = row
    if len(digests) != 1:
        raise RuntimeError("Panel positions/normals/prepared envelope differed across the three pairs")
    out = dict(phases=result,compiledSourceHashes=fingerprints,rows=args.rows,grid=args.grid,
        revision=dict(uat=[BASE_CORE,BASE_CALLER],previous=[PREV_CORE,PREV_CALLER],candidate=[
            subprocess.check_output(["git","-C",repo,"rev-parse","HEAD"],text=True).strip() for repo in (args.core,args.caller)]),
        scope="Two overlapping labelled grid plates, closed box body and lower layer. Joint clearance and real depth search; "
              "rotation constrained to exactly zero, with an identity-only quaternion adapter. "
              "Continuous rendering and real asset/engine/GPU behavior are unmeasured. "
              "All requests submitted as one burst. First visible is a proxy: first owner callback carrying fitted vectors "
              "and the actual prepared GarmentEnvelope59. Timing excludes digest/oracle validation after the loop.")
    return out


if __name__ == "__main__":
    main()
