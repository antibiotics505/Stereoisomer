[CmdletBinding()]
param([Parameter(Mandatory)][string]$OutputDirectory,[Parameter(Mandatory)][int]$GameProcessId,[int]$Adapter=0,[int]$Display=0,
 [Parameter(Mandatory)][int]$X,[Parameter(Mandatory)][int]$Y,
 [Parameter(Mandatory)][int]$Width,[Parameter(Mandatory)][int]$Height,[int]$Seconds=15)
$ErrorActionPreference="Stop"
$compiler=Get-Command cl.exe -ErrorAction Stop
$tempDir=Join-Path ([IO.Path]::GetTempPath()) ("fit-pixel-build-"+[guid]::NewGuid())
$source=Join-Path $PSScriptRoot "FirstPixelCapture.cpp"
$target=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
New-Item -ItemType Directory -Path $tempDir | Out-Null
Push-Location $tempDir
try {
    & $compiler.Source /nologo /EHsc /std:c++17 /O2 $source /Fe:capture.exe /link d3d11.lib dxgi.lib user32.lib dwmapi.lib
    if($LASTEXITCODE -ne 0){throw "Capture compilation failed"}
    & .\capture.exe $target $Adapter $Display $X $Y $Width $Height $Seconds $GameProcessId
    if($LASTEXITCODE -ne 0){throw "Capture incomplete"}
} finally {
    Pop-Location
    Remove-Item -LiteralPath $tempDir -Recurse -Force
}
