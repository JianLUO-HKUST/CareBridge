"""Explicit local setup for Chinese semantic embedding model (BAAI/bge-small-zh-v1.5 ONNX).

Downloads model weights and tokenizer into data/runtime/models/bge-small-zh-v1.5 (gitignored).
Never uploads or touches resident care records.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import paths

MODEL_FILES = (
    ('model.onnx', ('onnx/model_quantized.onnx', 'onnx/model.onnx', 'model.onnx')),
    ('tokenizer.json', ('tokenizer.json',)),
)


def load_config() -> dict:
    return paths.read_json(paths.CONFIG_DIR / 'embedding-model.json')


def resolve_worker_python() -> Path | None:
    mm_cfg_path = paths.CONFIG_DIR / 'multimodal.json'
    if mm_cfg_path.is_file():
        mm_cfg = paths.read_json(mm_cfg_path)
        wp = mm_cfg.get('worker_python')
        if wp:
            candidate = paths.workspace_path(wp)
            if candidate.is_file():
                return candidate
    return None


def check_runtime() -> tuple[bool, str]:
    """Return (available, python_executable_or_reason) for onnxruntime + tokenizers + numpy."""
    for py in filter(None, (Path(sys.executable), resolve_worker_python())):
        try:
            proc = subprocess.run(
                [str(py), '-c', 'import onnxruntime, tokenizers, numpy; print("ok")'],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0 and 'ok' in proc.stdout:
                return True, str(py)
        except Exception:
            continue
    return False, '未检测到 onnxruntime / tokenizers / numpy，请先运行 scripts/prepare_multimodal.cmd 或 pip install onnxruntime tokenizers numpy'


def download_file(urls: list[str], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + '.part')
    last_err: Exception | None = None
    for url in urls:
        try:
            print(f'正在下载 {target.name}：{url}')
            req = Request(url, headers={'User-Agent': 'CareBridge-Setup/1.0'})
            with urlopen(req, timeout=180) as resp, partial.open('wb') as out:
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    out.write(chunk)
            if partial.stat().st_size < 1024:
                raise RuntimeError(f'下载文件体积异常偏小：{partial.stat().st_size} bytes')
            partial.replace(target)
            print(f'已保存 {target.name}（{target.stat().st_size / (1024 * 1024):.1f} MB）')
            return
        except (OSError, URLError, RuntimeError) as err:
            last_err = err
            if partial.exists():
                partial.unlink(missing_ok=True)
    raise RuntimeError(f'无法下载 {target.name}：{last_err}')


def main() -> int:
    parser = argparse.ArgumentParser(description='CareBridge 本地中文语义向量模型准备与核验')
    parser.add_argument('--check', action='store_true', help='仅检查本地向量模型与运行时是否就绪')
    args = parser.parse_args()

    cfg = load_config()
    model_id = str(cfg.get('local_model_id') or 'BAAI/bge-small-zh-v1.5')
    model_dir = paths.workspace_path(cfg.get('local_model_dir') or 'data/runtime/models/bge-small-zh-v1.5')
    mirrors = [str(u).rstrip('/') for u in (cfg.get('hf_mirrors') or ['https://hf-mirror.com', 'https://huggingface.co'])]
    env_mirror = os.environ.get('HF_ENDPOINT', '').strip().rstrip('/')
    if env_mirror and env_mirror not in mirrors:
        mirrors.insert(0, env_mirror)

    missing = [local_name for local_name, _ in MODEL_FILES if not (model_dir / local_name).is_file() or (model_dir / local_name).stat().st_size < 1024]
    if args.check:
        if missing:
            print(f'本地中文语义模型缺失：{", ".join(missing)}（目录：{model_dir}）', file=sys.stderr)
            return 1
        rt_ok, rt_info = check_runtime()
        if not rt_ok:
            print(rt_info, file=sys.stderr)
            return 1
        print(f'本地中文语义向量模型已就绪：{model_id}（运行时：{rt_info}）')
        return 0

    for local_name, remote_candidates in MODEL_FILES:
        target = model_dir / local_name
        if target.is_file() and target.stat().st_size >= 1024:
            print(f'已存在 {local_name}，跳过下载。')
            continue
        urls = [f'{mirror}/{model_id}/resolve/main/{remote}' for mirror in mirrors for remote in remote_candidates]
        download_file(urls, target)

    rt_ok, rt_info = check_runtime()
    if not rt_ok:
        print('正在安装轻量 ONNX 语义向量运行时（onnxruntime / tokenizers / numpy）...')
        subprocess.run(
            [sys.executable, '-m', 'pip', 'install', 'onnxruntime', 'tokenizers', 'numpy'],
            check=True,
        )
        rt_ok, rt_info = check_runtime()
        if not rt_ok:
            print('安装后仍未检测到 ONNX 运行时：' + rt_info, file=sys.stderr)
            return 1
    print(f'本地中文语义向量模型已核验就绪：{model_id}（目录：{model_dir}，运行时：{rt_info}）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
