@echo off
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
pushd "%~dp0.."
python v0\manage.py prepare
if errorlevel 1 echo Please see the error above. No reset or deletion was performed.
popd
pause
endlocal
