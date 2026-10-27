"""Build a relocatable V0 folder from explicit source/data allowlists.

Never copies .git, .env, API keys, virtualenvs, logs or browser storage.
Restore by extracting/copying into a NEW directory, never over a running app.
"""
import argparse
import hashlib
import json
import shutil
import socket
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

import manage


def sha(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            result.update(block)
    return result.hexdigest()


def copy_tree(source, target):
    if not source.exists():
        raise ValueError('Missing delivery dependency: '+str(source))
    for path in source.rglob('*'):
        relative = path.relative_to(source)
        if any(p in {'.git','__pycache__'} for p in relative.parts):
            continue
        if path.is_symlink():
            raise ValueError('Symbolic link requires explicit review: '+str(path))
        if path.is_file():
            if path.name == '.env' or path.suffix in {'.pyc','.log'}:
                continue
            dest = target / relative
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,dest)


@contextmanager
def stopped_runtime():
    """Hold the same process-owner lock; refuse snapshot while any app owns it."""
    runtime=manage.V0/'runtime'
    stream=(runtime/'nursing-owner.lock').open('a+b')
    stream.seek(0); stream.write(b'0'); stream.flush(); stream.seek(0)
    try:
        if __import__('os').name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        stream.close()
        raise ValueError('请先关闭CareBridge启动窗口，再制作完整快照')
    sockets=[]
    try:
        status=runtime/'launch-status.json'
        if status.exists():
            from urllib.parse import urlsplit
            port=urlsplit(manage.read_json(status)['portal_url']).port
            for number in range(port,port+3):
                sock=socket.socket(); sockets.append(sock)
                sock.bind(('127.0.0.1',number))
        yield
    finally:
        for sock in sockets: sock.close()
        stream.close()


def snapshot(target):
    runtime=manage.V0/'runtime'
    with stopped_runtime():
        target.mkdir(parents=True,exist_ok=True)
        for name in ('ownership.json','baseline-status.json'):
            shutil.copyfile(runtime/name,target/name)
        with closing(sqlite3.connect((runtime/'carememory.sqlite').as_uri()+'?mode=ro',uri=True)) as source:
            with closing(sqlite3.connect(target/'carememory.sqlite')) as dest:
                source.backup(dest)
                if dest.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                    raise ValueError('Database snapshot integrity failed')
        for rel in ('media','health-plan','modules/plantcog/data'):
            if (runtime/rel).exists():copy_tree(runtime/rel,target/rel)


def verify(folder):
    folder=Path(folder).resolve()
    manifest=manage.read_json(folder/'delivery-manifest.json')
    expected=set()
    for entry in manifest['files']:
        path=(folder/entry['path']).resolve()
        if not path.is_relative_to(folder):raise ValueError('Invalid delivery manifest path')
        if not path.is_file() or sha(path)!=entry['sha256']:raise ValueError('Delivery file changed: '+entry['path'])
        expected.add(entry['path'])
    actual={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
    if actual != expected|{'delivery-manifest.json'}:raise ValueError('Unexpected delivery files; verify before first launch only')
    return {'verified_files':len(expected),'kind':manifest['kind']}


def build(folder, include_state=False):
    folder=Path(folder).resolve()
    if not folder.is_relative_to((manage.WORKSPACE/'work').resolve()):
        raise ValueError('Delivery output must be in workspace/work')
    if folder.exists():raise ValueError('Output already exists; choose a new folder')
    _,lock,_,_,_,_=manage.inspect_baseline()
    folder.mkdir(parents=True)
    # Application source/config/UI only, independent of the Git index.
    (folder/'v0').mkdir(exist_ok=True)
    for path in manage.V0.iterdir():
        if path.is_file() and path.suffix in {'.py','.cmd','.md'}:shutil.copyfile(path,folder/'v0'/path.name)
    for name in ('config','portal'):copy_tree(manage.V0/name,folder/'v0'/name)
    for name in ('docs/integration','contracts','integration-fixtures/shared-mock-v2.1/source'):
        copy_tree(manage.WORKSPACE/name,folder/name)
    shutil.copyfile(manage.WORKSPACE/'integration-fixtures/shared-mock-v2.1/source-manifest.json',folder/'integration-fixtures/shared-mock-v2.1/source-manifest.json')
    for entry in lock['repositories'].values():
        source=manage.workspace_path(entry['path'])
        for item in entry['files']:
            path=Path(item['path'])
            if path.name=='.env' or '.git' in path.parts:raise ValueError('Unsafe source entry')
            dest=folder/entry['path']/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source/path,dest)
        entry['checkout_type']='verified_snapshot'
    manage.write_json(folder/'v0/config/repositories.lock.json',lock)
    copy_tree(manage.WORKSPACE/'tmp/integration-audit-2026-10-23/runtime-node/node_modules',folder/'tmp/integration-audit-2026-10-23/runtime-node/node_modules')
    copy_tree(manage.V0/'runtime/models/whisper-base',folder/'v0/runtime/models/whisper-base')
    if include_state:snapshot(folder/'v0/runtime')
    files=[{'path':p.relative_to(folder).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size}
           for p in sorted(folder.rglob('*')) if p.is_file()]
    manage.write_json(folder/'delivery-manifest.json',dict(schema_version=1,kind='synthetic_demo_snapshot' if include_state else 'clean_baseline',files=files))
    return verify(folder)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['build','verify'])
    parser.add_argument('folder')
    parser.add_argument('--include-state',action='store_true')
    args=parser.parse_args()
    print(json.dumps(build(args.folder,args.include_state) if args.action=='build' else verify(args.folder),ensure_ascii=False))
