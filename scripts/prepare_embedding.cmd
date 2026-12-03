@echo off
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
pushd "%~dp0.."
python apps\portal\setup_embedding.py --check
if errorlevel 1 (
  echo 正在准备本地中文语义向量模型 bge-small-zh-v1.5 ^(量化 ONNX^)，需要联网下载约 23MB 模型文件。
  python apps\portal\setup_embedding.py
)
pause
popd
endlocal
