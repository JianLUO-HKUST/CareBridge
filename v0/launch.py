"""One foreground supervisor owns the portal and both local module processes."""
from __future__ import annotations

import argparse
import json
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
from portal_server import create_server
from nursing import NursingService
from runtime_adapters import adapt_modules

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent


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


def prepare_modules(lock, modules=None):
    modules = Path(modules or HERE / 'runtime/modules').resolve()
    if not modules.is_relative_to((HERE / 'runtime').resolve()):
        raise RuntimeError('模块运行副本必须位于独立运行目录')
    for key in ('health_plan', 'plantcog', 'rhythm_hand_heal'):
        if key not in lock['repositories']: continue
        entry = lock['repositories'][key]
        source = manage.workspace_path(entry['path'])
        target = modules / key
        for record in entry['files']:
            file = (target / record['path']).resolve()
            if not file.is_relative_to(target.resolve()):
                raise RuntimeError('非法源码路径')
            file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / record['path'], file)
    health = modules / 'health_plan'
    # Runtime-only, locked-source overlay: open the selected shared historical scenario.
    app = (health / 'app.js').read_text(encoding='utf-8')
    needle = "await loadDay('live', calendarInfo.today);"
    if app.count(needle) != 1:
        raise RuntimeError('健康计划初始化代码已变化，需重新核对适配')
    replacement = "const query = new URLSearchParams(location.search); const requested = query.get('carebridge_date'); const live = query.get('carebridge_mode') === 'live';\n      await loadDay(live ? 'live' : calendarInfo.mockDates.includes(requested) ? 'mock' : 'live', live ? requested || calendarInfo.today : calendarInfo.mockDates.includes(requested) ? requested : calendarInfo.today);\n      state.page = 'plans';"
    (health / 'app.js').write_text(app.replace(needle, replacement), encoding='utf-8')
    shared = WORKSPACE / 'integration-fixtures/shared-mock-v2.1/source'
    for rel in ('01_core_profile/resident_master.json', '04_carememory/profiles.json', '05_health_plan/health_plan_snapshots.json', '07_garden_care/downstream_interface_exports.json'):
        file = health / 'mock-data/wang-grandma' / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(shared / rel, file)
    # PlantCog's original device frame is removed only in the V0 runtime copy.
    plant = modules / 'plantcog'
    style = plant / 'public/css/styles.css'
    with style.open('a', encoding='utf-8') as out:
        out.write('\n/* V0 mobile host adaptation */\nhtml,body{min-width:0;background:#f5f6f2}.prototype-shell{display:block!important;padding:0!important;min-height:100dvh}.device-stage{padding:0!important;display:block!important}.phone{width:100%!important;max-width:480px;height:100dvh!important;min-height:0!important;border:0!important;border-radius:0!important;box-shadow:none!important;margin:0 auto}.phone-top,.home-indicator,.device-shadow{display:none!important}.app{height:100%!important;border-radius:0!important}.screen-content{padding-top:20px!important}\n')
    index = plant / 'server/index.js'
    code = index.read_text(encoding='utf-8')
    if 'app.listen(PORT, () =>' not in code:
        raise RuntimeError('园艺服务启动方式变化，需重新核对')
    index.write_text(code.replace('app.listen(PORT, () =>', "app.listen(PORT, '127.0.0.1', () =>"), encoding='utf-8')
    adapt_modules(modules)
    if 'rhythm_hand_heal' in lock['repositories']:
        from rhythm_adapter import adapt_rhythm
        adapt_rhythm(modules / 'rhythm_hand_heal')
    return modules


def wait_ready(url, process):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(80):
        if process.poll() is not None:
            raise RuntimeError('模块启动失败，请查看v0/runtime/logs中的日志')
        try:
            with opener.open(url, timeout=.5) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(.1)
    raise RuntimeError('模块启动超时，请查看运行日志')


def main():
    parser = argparse.ArgumentParser(description='启动CareBridge V0本地演示')
    parser.add_argument('--port', type=int, default=8760)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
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
            raise RuntimeError('演示端口已被占用。请先关闭已有的V0启动窗口，或使用--port指定其他端口')
        finally:
            for sock in reservations: sock.close()
        manage.prepare()
        nursing = NursingService()
        owned = OwnedProcesses()
        lock = manage.read_json(HERE / 'config/repositories.lock.json')
        modules = prepare_modules(lock)
        node = find_node()
        dependency_path = WORKSPACE / 'tmp/integration-audit-2026-10-23/runtime-node/node_modules'
        if not (dependency_path / 'express').exists():
            raise RuntimeError('园艺模块依赖缺失，请恢复已准备的联调依赖目录')
        log_dir = HERE / 'runtime/logs'
        log_dir.mkdir(parents=True, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(('OPENAI_', 'AI_', 'GARDEN_AI_', 'DEEPSEEK_', 'SUPABASE_', 'XFYUN_'))}
        env.update({'HOST': '127.0.0.1', 'AI_PROVIDER': 'mock', 'NODE_PATH': str(dependency_path), 'OPENAI_API_KEY': '', 'SUPABASE_URL': '', 'SUPABASE_SERVICE_ROLE_KEY': ''})
        state_dir = HERE / 'runtime/health-plan'
        state_dir.mkdir(parents=True, exist_ok=True)
        for key, script, port in [('health_plan', 'server.js', args.port + 1), ('plantcog', 'server/index.js', args.port + 2)]:
            log = (log_dir / f'{key}.log').open('a', encoding='utf-8')
            logs.append(log)
            child_env = {**env, 'PORT': str(port), 'HEALTH_PLAN_DATA_FILE': str(state_dir / 'state.json')}
            if key == 'health_plan':
                model_config = manage.read_json(HERE / 'config/nursing-model.json')
                child_env.update(OPENAI_API_KEY=os.environ.get(model_config['api_key_environment'], ''), OPENAI_BASE_URL=model_config['base_url'], OPENAI_MODEL=model_config['model'])
            child = subprocess.Popen([node, script], cwd=modules / key, env=child_env, stdout=log, stderr=log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            children.append(child)
            owned.add(child)
            endpoint = '/api/health' if key == 'health_plan' else '/api/v1/garden/meta/health'
            wait_ready(f'http://127.0.0.1:{port}{endpoint}', child)
        server = create_server(args.port, args.port + 1, args.port + 2, nursing_service=nursing)
        url = f'http://127.0.0.1:{args.port}/'
        manage.write_json(HERE / 'runtime/launch-status.json', {'portal_url': url, 'module_pids': [c.pid for c in children], 'cross_module_loop_connected': True, 'mode': 'synthetic_reviewed_loop_and_history'})
        print(f'CareBridge V0 已启动：{url}', flush=True)
        print('保留这个窗口。按 Ctrl+C 或关闭窗口后重新启动；后台模块由当前进程管理。', flush=True)
        if not args.no_browser: webbrowser.open(url)
        server.serve_forever(poll_interval=.3)
    except KeyboardInterrupt:
        print('\n正在停止本次启动的服务。')
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f'启动失败：{error}', file=sys.stderr)
        return 1
    finally:
        if server: server.server_close()
        elif nursing: nursing.close()
        for child in children:
            if child.poll() is None:
                child.terminate()
                try: child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        for log in logs: log.close()
        if owned: owned.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
