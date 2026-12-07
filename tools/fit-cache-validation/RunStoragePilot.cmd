@echo off
setlocal
set "pilotPy=%FIT_QA_PYTHON%"
if not defined pilotPy for %%I in (python.exe) do set "pilotPy=%%~$PATH:I"
if not defined pilotPy goto :nopy
for %%I in ("%pilotPy%") do set "pilotAbs=%%~fI"
if /i not "%pilotPy%"=="%pilotAbs%" goto :nopy
if not exist "%pilotAbs%" goto :nopy
if /i not "%pilotPy:\Microsoft\WindowsApps\=%"=="%pilotPy%" goto :nopy
"%pilotPy%" -I -B -S "%~dp0storage_pilot.py" %*
exit /b %errorlevel%
:nopy
echo Set FIT_QA_PYTHON to the absolute path of an installed Python 3.11+ python.exe. 1>&2
exit /b 2
