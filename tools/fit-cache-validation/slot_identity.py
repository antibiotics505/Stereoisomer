"""Check the production slot address against default .NET JSON bytes for both paths."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

import identity

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--caller", type=Path, required=True)
    parser.add_argument("--dotnet", default="dotnet")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        major = int(subprocess.check_output([args.dotnet, "--version"], text=True).split(".")[0])
        project = root / "Slot.csproj"
        project.write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType>'
                           f'<TargetFramework>net{major}.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings>'
                           '<Nullable>enable</Nullable></PropertyGroup></Project>')
        (root / "NuGet.Config").write_text('<configuration><packageSources><clear/></packageSources></configuration>')
        source = args.caller / "Source"
        work = (source / "FitWork59.cs").read_text()
        store = (source / "FitStore.cs").read_text()
        (root / "Outfit.cs").write_text(work[:work.index("public readonly record struct Box(")])
        (root / "Slot.cs").write_text(store[:store.index("public sealed record FitReceipt(")]
                                      .replace("using SharedFigureRuntime.Contracts;", ""))
        shutil.copy2(HERE / "SlotIdChecks.cs", root)
        (root / "Program.cs").write_text(
            'Console.WriteLine(System.Text.Json.JsonSerializer.Serialize(new { verified = SlotIdChecks.Run() }));')
        identity.compile_project(args.dotnet, project)
        subprocess.run([args.dotnet, root / f"bin/Release/net{major}.0/Slot.dll"], check=True)


if __name__ == "__main__":
    main()
