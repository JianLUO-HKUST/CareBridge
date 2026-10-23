@echo off
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
pushd "%~dp0.."
python v0\launch.py
if errorlevel 1 pause
popd
endlocal
