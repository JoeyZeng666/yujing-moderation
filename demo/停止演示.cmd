@echo off
setlocal
pushd "%~dp0"
set "PY=python"
if exist "..\.venv\Scripts\python.exe" set "PY=..\.venv\Scripts\python.exe"
"%PY%" -B -X utf8 server.py --stop
if errorlevel 1 pause
popd
endlocal
