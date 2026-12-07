"""One foreground supervisor owns the portal and both local Node module processes."""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

import manage
import paths
from nursing import NursingService
from portal_server import create_server

HERE = paths.PORTAL_ROOT
WORKSPACE = paths.REPO_ROOT


class OwnedProcesses:
    """Windows closes the job with its owner, including console-window closure."""
    def __init__(self):
        self.handle = None
        if os.name != 'nt':
            return
        import ctypes
        from ctypes import wintypes as w
        class Basic(ctypes.Structure):
            _fields_ = [('process_time', ctypes.c_longlong), ('job_time', ctypes.c_longlong), ('flags', w.DWORD), ('min_ws', ctypes.c_size_t), ('max_ws', ctypes.c_size_t), ('active', w.DWORD), ('affinity', ctypes.c_size_t), ('priority', w.DWORD), ('scheduling', w.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('basic', Basic), ('io', IO), ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t), ('peak_process', ctypes.c_size_t), ('peak_job', ctypes.c_size_t)]
        self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        self.api.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        self.api.CreateJobObjectW.restype = w.HANDLE
        self.api.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        self.api.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        self.api.CloseHandle.argtypes = [w.HANDLE]
        self.handle = self.api.CreateJobObjectW(None, None)
        info = Extended()
        info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.handle or not self.api.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            self.close()
            raise OSError('无法建立本次启动的服务生命周期管理')

    def add(self, process):
        if self.handle and not self.api.AssignProcessToJobObject(self.handle, int(process._handle)):
            raise OSError('无法绑定本次启动的模块进程')

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def find_node():
    found = shutil.which('node')
    if found:
        return found
    fallback = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
    if fallback.exists():
        return str(fallback)
    raise RuntimeError('未找到Node.js，请先安装或配置Node.js运行环境')


def apply_plantcog_vision_env(child_env, source=None):
    """Pass PlantCog vision, Xunfei speech, and optional Supabase into the garden process.

    launch strips AI_*, XFYUN_*, and SUPABASE_* so unrelated keys are not copied
    into every module, then forces AI_PROVIDER=mock and clears Supabase.
    PlantCog reads those names directly. loadEnv will not replace a provider or
    credential that is already set. Vision stays on mock unless both the API key
    and base URL are present. Speech is enabled only when all three Xunfei values
    are present. Supabase is passed only when both the URL and service role key
    are present; otherwise the garden process keeps the empty values and uses
    local JSON.
    """
    source = os.environ if source is None else source

    def val(name):
        return str(source.get(name) or '').strip()

    key = val('AI_API_KEY') or val('GARDEN_AI_API_KEY')
    base = val('AI_API_BASE_URL') or val('GARDEN_AI_API_BASE_URL')
    if key and base:
        provider = val('AI_PROVIDER') or val('GARDEN_AI_PROVIDER') or 'openai_compatible'
        model = val('AI_MODEL') or val('GARDEN_AI_MODEL') or 'gpt-6.2-sol'
        vision = val('AI_VISION_MODEL') or val('GARDEN_AI_VISION_MODEL') or model
        child_env['AI_PROVIDER'] = provider
        child_env['AI_API_BASE_URL'] = base
        child_env['AI_API_KEY'] = key
        child_env['AI_MODEL'] = model
        child_env['AI_VISION_MODEL'] = vision

    speech = {name: val(name) for name in ('XFYUN_APP_ID', 'XFYUN_API_KEY', 'XFYUN_API_SECRET')}
    if all(speech.values()):
        child_env.update(speech)

    supabase_url = val('SUPABASE_URL')
    supabase_key = val('SUPABASE_SERVICE_ROLE_KEY')
    if supabase_url and supabase_key:
        child_env['SUPABASE_URL'] = supabase_url
        child_env['SUPABASE_SERVICE_ROLE_KEY'] = supabase_key
    return child_env


def wait_ready(url, process):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(80):
        if process.poll() is not None:
            raise RuntimeError('模块启动失败，请查看运行目录 logs 中的日志')
        try:
            with opener.open(url, timeout=.5) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(.1)
    raise RuntimeError('模块启动超时，请查看运行日志')


def main():
    paths.load_root_env()
    parser = argparse.ArgumentParser(description='启动 CareBridge 本地服务')
    parser.add_argument('--port', type=int, default=paths.app_config().get('default_port', 8760))
    parser.add_argument('--dataset', help='数据集名称或目录（默认读 apps/portal/config/app.json）')
    parser.add_argument('--instance', help='运行态实例名称（默认 default）')
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if args.dataset:
        os.environ['CAREBRIDGE_DATASET_DIR'] = str(paths.dataset_dir(args.dataset))
    if args.instance:
        os.environ['CAREBRIDGE_RUNTIME_DIR'] = str(paths.runtime_dir(args.instance))
    children, logs, server, owned, nursing = [], [], None, None, None
    try:
        if not 1024 <= args.port <= 65533:
            raise RuntimeError('端口范围须在1024–65533之间')
        reservations = []
        try:
            for port in range(args.port, args.port + 3):
                sock = socket.socket()
                reservations.append(sock)
                sock.bind(('127.0.0.1', port))
        except OSError:
            raise RuntimeError('演示端口已被占用。请先关闭已有的启动窗口，或使用--port指定其他端口')
        finally:
            for sock in reservations:
                sock.close()
        ds_dir = paths.dataset_dir()
        rt_dir = paths.runtime_dir()
        os.environ['CAREBRIDGE_DATASET_DIR'] = str(ds_dir)
        os.environ['CAREBRIDGE_RUNTIME_DIR'] = str(rt_dir)
        manage.prepare(runtime_dir=rt_dir, dataset=ds_dir)
        nursing = NursingService(db=rt_dir / 'carememory.sqlite')
        owned = OwnedProcesses()
        node = find_node()
        dependency_path = paths.NODE_MODULES_DIR
        if not (dependency_path / 'express').exists():
            raise RuntimeError('Node 依赖缺失，请先在仓库根目录运行 npm ci 或 scripts/prepare.cmd')
        log_dir = rt_dir / 'logs'
        log_dir.mkdir(parents=True, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(('OPENAI_', 'AI_', 'GARDEN_AI_', 'DEEPSEEK_', 'SUPABASE_', 'XFYUN_'))}
        env.update({
            'HOST': '127.0.0.1',
            'AI_PROVIDER': 'mock',
            'NODE_PATH': str(dependency_path),
            'OPENAI_API_KEY': '',
            'SUPABASE_URL': '',
            'SUPABASE_SERVICE_ROLE_KEY': '',
            'CAREBRIDGE_DATASET_DIR': str(ds_dir),
            'CAREBRIDGE_RUNTIME_DIR': str(rt_dir),
        })
        hp_state_dir = rt_dir / 'health-plan'
        hp_state_dir.mkdir(parents=True, exist_ok=True)
        pc_data_dir = rt_dir / 'plantcog'
        pc_data_dir.mkdir(parents=True, exist_ok=True)
        services = [
            ('health_plan', paths.HEALTH_PLAN_DIR, 'server.js', args.port + 1, '/api/health'),
            ('plantcog', paths.PLANTCOG_DIR, 'server/index.js', args.port + 2, '/api/v1/garden/meta/health'),
        ]
        for key, cwd, script, port, endpoint in services:
            log = (log_dir / f'{key}.log').open('a', encoding='utf-8')
            logs.append(log)
            child_env = {
                **env,
                'PORT': str(port),
                'HEALTH_PLAN_DATA_FILE': str(hp_state_dir / 'state.json'),
                'PLANTCOG_DATA_DIR': str(pc_data_dir),
            }
            if key == 'health_plan':
                model_config = manage.read_json(paths.CONFIG_DIR / 'nursing-model.json')
                ds_cfg, _ = nursing._deepseek_config()
                child_env.update(
                    OPENAI_API_KEY=(ds_cfg.api_key if ds_cfg else os.environ.get(model_config['api_key_environment'], '')),
                    OPENAI_BASE_URL=(ds_cfg.base_url if ds_cfg else os.environ.get('DEEPSEEK_BASE_URL', model_config['base_url'])),
                    OPENAI_MODEL=(ds_cfg.model if ds_cfg else os.environ.get('DEEPSEEK_MODEL', model_config['model'])),
                )
            elif key == 'plantcog':
                apply_plantcog_vision_env(child_env)
            child = subprocess.Popen(
                [node, script],
                cwd=cwd,
                env=child_env,
                stdout=log,
                stderr=log,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            children.append(child)
            owned.add(child)
            wait_ready(f'http://127.0.0.1:{port}{endpoint}', child)
        server = create_server(args.port, args.port + 1, args.port + 2, nursing_service=nursing)
        url = f'http://127.0.0.1:{args.port}/'
        manage.write_json(rt_dir / 'launch-status.json', {
            'portal_url': url,
            'dataset_dir': str(ds_dir),
            'runtime_dir': str(rt_dir),
            'module_pids': [c.pid for c in children],
            'cross_module_loop_connected': True,
            'mode': 'synthetic_reviewed_loop_and_history',
        })
        print(f'CareBridge 已启动：{url}', flush=True)
        print(f'数据集：{ds_dir.name} | 运行态：{rt_dir.relative_to(WORKSPACE)}', flush=True)
        print('保留这个窗口。按 Ctrl+C 或关闭窗口后重新启动；后台模块由当前进程管理。', flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        server.serve_forever(poll_interval=.3)
    except KeyboardInterrupt:
        print('\n正在停止本次启动的服务。')
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f'启动失败：{error}', file=sys.stderr)
        return 1
    finally:
        if server:
            server.server_close()
        elif nursing:
            nursing.close()
        for child in children:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        for log in logs:
            log.close()
        if owned:
            owned.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
