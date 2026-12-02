@echo off
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
pushd "%~dp0.."
if not exist "node_modules\express" (
  echo 正在安装 Node 依赖...
  call npm ci
  if errorlevel 1 (
    echo Node 依赖安装失败，请检查 Node.js / npm 环境。
    popd
    pause
    exit /b 1
  )
)
python apps\portal\manage.py prepare %*
if errorlevel 1 echo 准备失败，请查看上方报错。未删除或重置已有数据。
popd
pause
endlocal
