"""Explicit, temporary phone access. No external connection without --connect."""
import argparse
import hashlib
import json
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import launch
from phone_gateway import create_gateway


def main():
    parser=argparse.ArgumentParser(description='受保护的iPhone临时HTTPS测试入口')
    parser.add_argument('--connect',action='store_true',help='明确允许经Cloudflare开放本次受密码保护的合成演示服务')
    parser.add_argument('--prompt',action='store_true',help='在Python中显示中文说明并由用户确认开启')
    parser.add_argument('--cloudflared',type=Path)
    args=parser.parse_args()
    if args.prompt and not args.connect:
        print('此操作会经Cloudflare生成临时HTTPS地址，供iPhone访问合成演示数据。',flush=True)
        print('请先关闭普通CareBridge启动窗口。页面、照片和录音请求会经过Cloudflare。',flush=True)
        print('测试需临时账号密码；请只使用合成数据，不转发密码。',flush=True)
        try:answer=input('是否开启本次外网测试入口？[Y/N] ').strip().lower()
        except (EOFError,KeyboardInterrupt):
            print('\n未获得确认，没有建立外部连接。');return 0
        if answer not in {'y','yes'}:
            print('已取消，没有建立外部连接。');return 0
        args.connect=True
    client=args.cloudflared or shutil.which('cloudflared') or launch.HERE.parent/'tmp/iphone-test-tools/cloudflared.exe'
    if not args.connect:
        print('未建立外部连接。开启需显式使用--connect；访问流量将经过Cloudflare。')
        print('此模式仅用于合成数据测试；电脑需保持联网，关闭窗口即停止本次入口。')
        print('cloudflared已准备：'+str(Path(client).is_file()))
        return 0
    if not Path(client).is_file():
        print('缺少cloudflared。请先从Cloudflare官方下载便携版，保存到tmp/iphone-test-tools/cloudflared.exe。')
        return 1
    spec=json.loads((launch.HERE/'config/iphone-tunnel-client.json').read_text(encoding='utf-8'))
    with Path(client).open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=spec['sha256']:
            print('cloudflared校验未通过，未启动任何外部连接。');return 1
    if any((Path.home()/'.cloudflared'/name).exists() for name in ('config.yml','config.yaml')):
        print('检测到已有Cloudflare配置；为避免影响其他项目，请先单独核对配置，不自动启动。');return 1
    children=[];owner=launch.OwnedProcesses();server=None;serving=False
    try:
        # Own a separate port set and never attach to or kill an existing app.
        for port in range(8860,8863):
            with socket.socket() as check:check.bind(('127.0.0.1',port))
        # Secret lives only in process memory and the user's console, not logs/files.
        password=secrets.token_urlsafe(18)
        server=create_gateway(8870,8860,'carebridge',password)
        portal=subprocess.Popen([sys.executable,str(launch.HERE/'launch.py'),'--port','8860','--no-browser'],cwd=launch.WORKSPACE,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        children.append(portal);owner.add(portal)
        launch.wait_ready('http://127.0.0.1:8860/api/v0/overview',portal)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        serving=True
        print('正在建立本次受密码保护的HTTPS地址，最多等待60秒…',flush=True)
        env={k:v for k,v in os.environ.items() if not k.endswith(('_API_KEY','_TOKEN','_SECRET'))}
        tunnel=subprocess.Popen([str(client),'tunnel','--no-autoupdate','--url','http://127.0.0.1:8870'],
                                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env=env,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        children.append(tunnel);owner.add(tunnel)
        lines=queue.Queue()
        def read():
            for line in tunnel.stdout:lines.put(line)
        threading.Thread(target=read,daemon=True).start()
        deadline=time.monotonic()+60;url=None
        while time.monotonic()<deadline and tunnel.poll() is None:
            try:line=lines.get(timeout=.5)
            except queue.Empty:continue
            match=re.search(r'https://[a-z0-9-]+\.trycloudflare\.com',line)
            if match:url=match[0];break
        if not url:raise RuntimeError('未能生成临时HTTPS地址；已停止本次入口，可检查网络后重试')
        print('\n请在iPhone Safari打开：'+url,flush=True)
        print('账号：carebridge\n本次临时密码：'+password,flush=True)
        print('仅测试合成数据。电脑保持联网；按Ctrl+C或关闭窗口停止入口。',flush=True)
        while tunnel.poll() is None and portal.poll() is None:time.sleep(.5)
        raise RuntimeError('本次服务已停止，请重新启动获取新地址和密码')
    except KeyboardInterrupt:
        print('本次iPhone测试入口已关闭。')
    except (OSError,RuntimeError) as error:
        print(str(error));return 1
    finally:
        if server:
            if serving:server.shutdown()
            server.server_close()
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:child.kill();child.wait()
        owner.close()
    return 0


if __name__=='__main__':raise SystemExit(main())
