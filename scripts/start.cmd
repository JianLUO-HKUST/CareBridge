@echo off
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
pushd "%~dp0.."
if not exist "node_modules\express" (
  echo 检测到缺少 Node 依赖，正在自动执行 npm ci...
  call npm ci
  if errorlevel 1 (
    echo Node 依赖安装失败，请检查 Node.js / npm 环境。
    popd
    pause
    exit /b 1
  )
)
python apps\portal\launch.py %*
if errorlevel 1 pause
popd
endlocal
