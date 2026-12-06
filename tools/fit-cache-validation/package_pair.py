"""Exercise the caller's real startup guard with the rebased, former candidate and UAT contract surfaces."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from presentation import declaration
from run import git_text

UAT = "00096011a00ba23bb57d876812c9c96cce39c1aa"
PREVIOUS = "8c81391c6b752acd5218503ea6b3ccd4cc75ac2a"


def check(args, path, revision, guard, major):
    source_dir = "SharedCore/Source/"
    if revision:
        listing = subprocess.check_output(["git", "-C", args.core, "ls-tree", "-r", "--name-only", revision, source_dir], text=True).splitlines()
    else:
        listing = [p.relative_to(args.core).as_posix() for p in (args.core / source_dir).glob("*.cs")]

    def read(name):
        file = source_dir + name
        return git_text(args.core, revision, file) if revision else (args.core / file).read_text()

    for file in listing:
        name = Path(file).name
        if name.startswith("Fit") and name.endswith(".cs"):
            (path / name).write_text(read(name))
    # Reflection only uses the method signatures. Compile those from the selected checkout.
    behavior = read("BehaviorContractsV1.cs")
    start = behavior.index("    public static (Vector3[] Positions, Vector3[] Normals, RigidPoseDiagnosticV1[]")
    rigid = behavior[start:behavior.index("=>", start)]
    apparel = read("ConsumerContractsV1.cs")
    wear = ""
    if "public static long WearRevision(" in apparel:
        wear = declaration(apparel, "public static long WearRevision(").split("=>")[0] + "=> throw new NotImplementedException();"
    (path / "Surface.cs").write_text(
        "using System.Reflection; using UnityEngine; using Verse;\n"
        "namespace UnityEngine {public struct Vector3 {}} namespace Verse {public class Pawn {}}\n"
        "namespace SharedFigureRuntime.Contracts {public readonly struct RigidPoseDiagnosticV1 {}\n"
        "public static class ApparelV1 {" + wear + "} public static class ApparelContactV1 {" + rigid +
        "=> throw new NotImplementedException();}}\n"
        "internal static class Guard {" + guard + " public static void Main()=>Console.WriteLine(HasStereoisomerBehaviorContract());}"
    )
    (path / "SharedFigureRuntime.csproj").write_text(
        f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net{major}.0</TargetFramework>'
        '<ImplicitUsings>enable</ImplicitUsings><AllowUnsafeBlocks>true</AllowUnsafeBlocks></PropertyGroup></Project>'
    )
    (path / "NuGet.Config").write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    proc = subprocess.run([args.dotnet, "build", "-c", "Release", "-v", "quiet", "-p:UseSharedCompilation=false"],
                          cwd=path, capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(proc.stdout + proc.stderr)
    assembly = path / f"bin/Release/net{major}.0/SharedFigureRuntime.dll"
    result = subprocess.check_output([args.dotnet, assembly], text=True).strip()
    if result not in ("True", "False"):
        raise ValueError(result)
    return result == "True"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, required=True)
    parser.add_argument("--caller", type=Path, required=True)
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    major = int(subprocess.check_output([args.dotnet, "--version"], text=True).split(".")[0])
    guard = declaration((args.caller / "Source/Playback.cs").read_text(), "internal static bool HasStereoisomerBehaviorContract()")
    old_guard = declaration(git_text(args.caller, "1bef4d63f52ecd6ed9534f2047a4eb0bdb08f8f7", "Source/Playback.cs"),
                            "internal static bool HasStereoisomerBehaviorContract()")
    evidence = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, ref, source, expected in [("matched", None, guard, True), ("previous-core", PREVIOUS, guard, False),
                                            ("uat-core", UAT, guard, False), ("former-guard-previous-core", PREVIOUS, old_guard, True)]:
            path = Path(tmp) / name
            path.mkdir()
            got = check(args, path, ref, source, major)
            evidence.append(dict(case=name, core=ref or "working tree", guardSHA256=hashlib.sha256(source.encode()).hexdigest(),
                                 accepted=got, expected=expected))
            if got != expected:
                raise AssertionError(evidence[-1])
    args.output.write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    main()
