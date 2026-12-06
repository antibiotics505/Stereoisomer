"""Differentially verify the installed provider's visibility fast path against its full rule engine."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

import identity

HERE=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--caller",type=Path,required=True);p.add_argument("--dotnet",default="dotnet")
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="fit-visibility-") as tmp:
        t=Path(tmp);major=int(subprocess.check_output([a.dotnet,"--version"],text=True).split(".")[0])
        project=t/"Check.csproj"
        project.write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net{major}.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings></PropertyGroup></Project>')
        (t/"NuGet.Config").write_text('<configuration><packageSources><clear/></packageSources></configuration>')
        shutil.copy2(a.caller/"Source/ApparelVisualRules59.cs",t);shutil.copy2(HERE/"VisibilityFastChecks.cs",t)
        identity.compile_project(a.dotnet,project)
        subprocess.run([a.dotnet,t/f"bin/Release/net{major}.0/Check.dll"],check=True)

if __name__=="__main__":main()
