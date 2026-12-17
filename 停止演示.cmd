@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHON=python"
where py >nul 2>nul && set "PYTHON=py -3"
%PYTHON% -X utf8 -m yujing stop
if errorlevel 1 pause
