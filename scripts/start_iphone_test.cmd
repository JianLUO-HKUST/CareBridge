@echo off
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
pushd "%~dp0.."
python apps\portal\iphone_test.py --prompt
set "EXIT_CODE=%errorlevel%"
popd
echo CareBridge phone test stopped. Exit code: %EXIT_CODE%
echo This window stays open so you can review the output above.
pause
endlocal & exit /b %EXIT_CODE%
