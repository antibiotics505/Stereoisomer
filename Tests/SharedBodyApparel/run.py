"""Run the shared runtime's loader, registration and two apparel decisions with a controlled Def database."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
repo = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else here.parents[1]
runtime = (repo / "SharedCore/Source/ApparelRuntime.cs").read_text(encoding="utf-8")
# Draw and fit are unrelated to these queries and require the real mesh API.
source = runtime[:runtime.index("    internal static void Draw(")] + "}\n"
with tempfile.TemporaryDirectory(prefix="shared-body-apparel-") as temp:
    out = Path(temp)
    (out / "ApparelRuntime.cs").write_text(source, encoding="utf-8")
    shutil.copyfile(here / "Program.cs", out / "Program.cs")
    (out / "Test.csproj").write_text(
        '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net9.0</TargetFramework>'
        '<ImplicitUsings>enable</ImplicitUsings></PropertyGroup></Project>', encoding="utf-8")
    sys.exit(subprocess.run([os.environ.get("DOTNET", "dotnet"), "run", "--project", temp]).returncode)
