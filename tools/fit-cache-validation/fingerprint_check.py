"""Compare real fingerprint methods, including bit patterns and non-packed engine vector layouts."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

PREVIOUS="aad3616c2c5942fbe758f4b494d993c6b77348a8"
FILE="Source/ClothingFitCache59.cs"


def methods(src, name):
    start=src.index(' static readonly System.Runtime.CompilerServices.ConditionalWeakTable<Part,string>')
    end=src.index(' public static string Key(',start)
    vectors=next(line for line in src.splitlines() if 'internal static void Vectors(' in line)
    return ('using System.Security.Cryptography;\nusing System.Runtime.CompilerServices;\n'
            'using System.Runtime.InteropServices;\nusing System.Text;\nstatic class '+name+' {\n'
            +src[start:end]+vectors+'\n'+('public static bool UsedPacked=>packedXyz;\n' if name=='Current' else '')+'}\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--caller',required=True,type=Path)
    p.add_argument('--dotnet',default='dotnet')
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args()
    baseline=subprocess.check_output(['git','-C',a.caller,'show',PREVIOUS+':'+FILE],text=True)
    candidate=(a.caller/FILE).read_text()
    result={}
    for name,offsets,size in [('xyz',(0,4,8),12),('zyx',(8,4,0),12),('padded',(0,4,8),16)]:
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'NuGet.Config').write_text('<configuration><packageSources><clear/></packageSources></configuration>')
            (d/'Test.csproj').write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net9.0</TargetFramework>'
                '<OutputType>Exe</OutputType><ImplicitUsings>enable</ImplicitUsings></PropertyGroup></Project>')
            for label,s in (('Prior',baseline),('Current',candidate)):
                (d/(label+'.cs')).write_text(methods(s,label))
            fields='\n'.join(f'[FieldOffset({off})] public float {field};' for off,field in zip(offsets,'xyz'))
            (d/'Vector3.cs').write_text(f'using System.Runtime.InteropServices;\n[StructLayout(LayoutKind.Explicit,Size={size})]'
                +'struct Vector3{'+fields+'\npublic Vector3(float x,float y,float z){this.x=x;this.y=y;this.z=z;}}')
            shutil.copy(Path(__file__).with_name('FingerprintChecks.cs'),d)
            subprocess.run([a.dotnet,'build','Test.csproj','-c','Release','-p:UseSharedCompilation=false'],cwd=d,check=True)
            output=subprocess.check_output([a.dotnet,d/'bin/Release/net9.0/Test.dll'],cwd=d,text=True)
            r=json.loads(output.splitlines()[-1])
            if r['packed']!=(name=='xyz'):raise ValueError('Wrong layout branch')
            result[name]=r
    a.output.write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    main()
