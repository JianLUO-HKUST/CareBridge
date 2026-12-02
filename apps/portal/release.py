"""Build a relocatable CareBridge snapshot from explicit source/data allowlists.

Never copies .git, .env, API keys, virtualenvs, logs or browser storage.
Restore by extracting/copying into a NEW directory, never over a running app.
"""
import argparse
import hashlib
import json
import os
import shutil
import socket
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

import manage
import paths


def sha(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def copy_tree(source, target):
    if not source.exists():
        raise ValueError('Missing delivery dependency: ' + str(source))
    for path in source.rglob('*'):
        relative = path.relative_to(source)
        if any(p in {'.git', '__pycache__'} for p in relative.parts):
            continue
        if path.is_symlink():
            raise ValueError('Symbolic link requires explicit review: ' + str(path))
        if path.is_file():
            if path.name == '.env' or path.suffix in {'.pyc', '.log'}:
                continue
            dest = target / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)


@contextmanager
def stopped_runtime():
    """Hold the same process-owner lock; refuse snapshot while any app owns it."""
    runtime = paths.runtime_dir()
    runtime.mkdir(parents=True, exist_ok=True)
    stream = (runtime / 'nursing-owner.lock').open('a+b')
    stream.seek(0)
    stream.write(b'0')
    stream.flush()
    stream.seek(0)
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        stream.close()
        raise ValueError('请先关闭CareBridge启动窗口，再制作完整快照')
    sockets = []
    try:
        status = runtime / 'launch-status.json'
        if status.exists():
            from urllib.parse import urlsplit
            port = urlsplit(manage.read_json(status)['portal_url']).port
            for number in range(port, port + 3):
                sock = socket.socket()
                sockets.append(sock)
                sock.bind(('127.0.0.1', number))
        yield
    finally:
        for sock in sockets:
            sock.close()
        stream.close()


def snapshot(target):
    runtime = paths.runtime_dir()
    with stopped_runtime():
        target.mkdir(parents=True, exist_ok=True)
        for name in ('ownership.json', 'baseline-status.json'):
            if (runtime / name).exists():
                shutil.copyfile(runtime / name, target / name)
        with closing(sqlite3.connect((runtime / 'carememory.sqlite').as_uri() + '?mode=ro', uri=True)) as source:
            with closing(sqlite3.connect(target / 'carememory.sqlite')) as dest:
                source.backup(dest)
                if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Database snapshot integrity failed')
        for rel in ('media', 'health-plan', 'plantcog'):
            if (runtime / rel).exists():
                copy_tree(runtime / rel, target / rel)


def verify(folder):
    folder = Path(folder).resolve()
    manifest = manage.read_json(folder / 'delivery-manifest.json')
    expected = set()
    for entry in manifest['files']:
        path = (folder / entry['path']).resolve()
        if not path.is_relative_to(folder):
            raise ValueError('Invalid delivery manifest path')
        if not path.is_file() or sha(path) != entry['sha256']:
            raise ValueError('Delivery file changed: ' + entry['path'])
        expected.add(entry['path'])
    actual = {p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
    if actual != expected | {'delivery-manifest.json'}:
        raise ValueError('Unexpected delivery files; verify before first launch only')
    return {'verified_files': len(expected), 'kind': manifest['kind']}


def build(folder, include_state=False):
    folder = Path(folder).resolve()
    if not folder.is_relative_to((paths.REPO_ROOT / 'work').resolve()):
        raise ValueError('Delivery output must be in workspace/work')
    if folder.exists():
        raise ValueError('Output already exists; choose a new folder')
    manage.inspect_baseline()
    folder.mkdir(parents=True)
    for rel in ('apps/portal', 'modules', 'contracts', 'scripts', 'docs/integration', 'docs/changes', 'data/datasets'):
        src = paths.REPO_ROOT / rel
        if src.exists():
            copy_tree(src, folder / rel)
    for root_file in ('README.md', 'package.json', 'package-lock.json'):
        src = paths.REPO_ROOT / root_file
        if src.is_file():
            shutil.copyfile(src, folder / root_file)
    if paths.NODE_MODULES_DIR.exists():
        copy_tree(paths.NODE_MODULES_DIR, folder / 'node_modules')
    whisper_dir = paths.RUNTIMES_ROOT / 'models/whisper-base'
    if whisper_dir.exists():
        copy_tree(whisper_dir, folder / 'data/runtime/models/whisper-base')
    if include_state:
        snapshot(folder / 'data/runtime' / paths.runtime_dir().name)
    files = [
        {'path': p.relative_to(folder).as_posix(), 'sha256': sha(p), 'bytes': p.stat().st_size}
        for p in sorted(folder.rglob('*'))
        if p.is_file()
    ]
    manage.write_json(
        folder / 'delivery-manifest.json',
        dict(schema_version=1, kind='synthetic_demo_snapshot' if include_state else 'clean_baseline', files=files),
    )
    return verify(folder)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['build', 'verify'])
    parser.add_argument('folder')
    parser.add_argument('--include-state', action='store_true')
    args = parser.parse_args()
    print(json.dumps(build(args.folder, args.include_state) if args.action == 'build' else verify(args.folder), ensure_ascii=False))
