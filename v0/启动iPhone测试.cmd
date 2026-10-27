@echo off
chcp 65001 >nul
setlocal
set PYTHONIOENCODING=utf-8
pushd "%~dp0.."
echo 此操作会经Cloudflare生成临时HTTPS地址，供iPhone访问合成演示数据。
echo 请先关闭普通CareBridge启动窗口。原始音频、图片和页面请求会经过Cloudflare。
echo 测试需临时账号密码；不要填写真实老人信息或转发密码。
choice /c YN /n /m "是否开启本次外网测试入口？[Y/N] "
if errorlevel 2 goto done
python v0/iphone_test.py --connect
pause
:done
popd
endlocal
