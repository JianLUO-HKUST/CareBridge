@echo off
setlocal
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
pushd "%~dp0.."
if errorlevel 1 goto path_error
where python >nul 2>nul
if errorlevel 1 goto python_error
python -u v0/iphone_test.py --prompt
set "CAREBRIDGE_PHONE_EXIT=%ERRORLEVEL%"
echo.
echo CareBridge phone test stopped. Exit code: %CAREBRIDGE_PHONE_EXIT%
goto done
:python_error
echo Python was not found. Please contact the project maintainer.
goto done
:path_error
echo The CareBridge project folder could not be opened.
:done
echo This window stays open so you can read any error above.
pause
popd
endlocal
