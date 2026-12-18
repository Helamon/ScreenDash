@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PY=.runtime\tools\python.exe"
if exist "%PY%" goto install
echo ScreenDash - First run: downloading local Python from NuGet and packages from PyPI.
echo No administrator privileges required. See README.md for manual setup.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;" ^
  "$tmp=New-Item -ItemType Directory -Path ('.runtime-'+[guid]::NewGuid()); $pkg=Join-Path $tmp.FullName 'python.zip';" ^
  "Invoke-WebRequest -UseBasicParsing -Uri 'https://api.nuget.org/v3-flatcontainer/python/3.13.14/python.3.13.14.nupkg' -OutFile $pkg;" ^
  "if ((Get-FileHash -LiteralPath $pkg -Algorithm SHA256).Hash -ne '9ac15cfa6cab1115c83d48f2af55c554efa4d1bb044bbc4ab1c9d17ad426e16c') { throw 'Python SHA-256 mismatch' };" ^
  "Expand-Archive -LiteralPath $pkg -DestinationPath $tmp.FullName; Remove-Item -LiteralPath $pkg; Rename-Item -LiteralPath $tmp.FullName -NewName '.runtime'"
if errorlevel 1 goto fail
:install
"%PY%" -I -B tools\bootstrap.py
if errorlevel 1 goto fail
if /i "%~1"=="--setup-only" goto done
if /i "%~1"=="--check-ui" goto check
start "" ".runtime\tools\pythonw.exe" -s -B -X utf8 src\desktop.py
if errorlevel 1 goto fail
:done
popd
exit /b 0
:check
"%PY%" -s -B -X utf8 src\desktop.py --check-ui --show-console
if errorlevel 1 goto fail
goto done
:fail
echo ScreenDash setup or startup failed. See docs/GUIDE.md for recovery.
if "%~1"=="" pause
popd
exit /b 1
