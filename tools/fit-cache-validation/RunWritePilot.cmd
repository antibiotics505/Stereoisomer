@echo off
setlocal
if "%~1"=="" (
  echo Usage: Run.cmd E:\FitQA\new-run [E:\FitQA\game-spec.json]
  exit /b 2
)
py -3 -B "%~dp0run_write_pilot.py" %*
exit /b %errorlevel%
