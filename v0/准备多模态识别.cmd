@echo off
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
pushd "%~dp0.."
python v0/setup_multimodal.py --check
if errorlevel 1 (
  echo 正在准备本地语音转写与图片识字，需要联网下载依赖和模型。
  python v0/setup_multimodal.py
)
pause
popd
endlocal
