"""Offline V0 baseline preparation. No network, model calls or source mutations."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
V0 = WORKSPACE / 'v0'


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def workspace_path(relative):
    result = (WORKSPACE / relative).resolve()
    if not result.is_relative_to(WORKSPACE):
        raise ValueError(f'Path outside workspace: {relative}')
    return result


def file_digest(data, entry):
    if 'sha256' in entry:
        return hashlib.sha256(data).hexdigest(), entry['sha256']
    digest = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
    return digest, entry['blob_sha']


def repair_crlf_to_locked_bytes(path, data, entry):
    """Windows checkouts may expand LF snapshots to CRLF; restore locked LF bytes when that is the only drift."""
    if b'\r\n' not in data:
        return data
    normalized = data.replace(b'\r\n', b'\n')
    digest, expected = file_digest(normalized, entry)
    if digest != expected:
        return data
    if 'bytes' in entry and entry['bytes'] != len(normalized):
        return data
    path.write_bytes(normalized)
    return normalized


def verify_files(base, entries, *, repair_crlf=False):
    for entry in entries:
        path = (base / entry['path']).resolve()
        if not path.is_relative_to(base.resolve()):
            raise ValueError('Invalid manifest path')
        data = path.read_bytes()
        if repair_crlf:
            data = repair_crlf_to_locked_bytes(path, data, entry)
        digest, expected = file_digest(data, entry)
        if digest != expected:
            raise ValueError(f'Source changed; review before using: {path}')


def inspect_baseline():
    config = read_json(V0 / 'config/modules.json')
    lock = read_json(V0 / 'config/repositories.lock.json')
    sources = {}
    for key, entry in lock['repositories'].items():
        source = workspace_path(entry['path'])
        # audited_text_snapshot is LF-locked; repair harmless Windows CRLF drift before hashing.
        verify_files(source, entry['files'], repair_crlf=entry.get('checkout_type') == 'audited_text_snapshot')
        if entry['checkout_type'] == 'git':
            commit = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
            if commit != entry['commit']:
                raise ValueError(f'Unexpected Git HEAD: {key}')
        sources[key] = {'commit': entry['commit'], 'verified_files': len(entry['files']), 'source_verified': True}
    dataset = workspace_path(config['dataset'])
    manifest = read_json(dataset / 'source-manifest.json')
    # Shared mock is LF-locked in the manifest; repair Windows CRLF checkout drift.
    verify_files(dataset / 'source', manifest['files'], repair_crlf=True)
    profiles = read_json(dataset / 'source/04_carememory/profiles.json')
    master = read_json(dataset / 'source/01_core_profile/resident_master.json')
    if len(profiles) != 1 or profiles[0]['resident_id'] != config['canonical_resident_id']:
        raise ValueError('Shared roster identity mismatch')
    for key in ('resident_id', 'full_name', 'birth_date', 'room', 'bed'):
        if profiles[0][key] != master[key]:
            raise ValueError(f'Conflicting profile field: {key}')
    observations = [json.loads(s) for s in (dataset / 'source/04_carememory/observations.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    if len({r['observation_id'] for r in observations}) != len(observations):
        raise ValueError('Duplicate source observation IDs')
    return config, lock, sources, manifest, profiles[0], observations


def prepare(runtime_dir=None):
    config, lock, sources, manifest, profile, observations = inspect_baseline()
    runtime = Path(runtime_dir).resolve() if runtime_dir else V0 / 'runtime'
    if not runtime.is_relative_to((V0 / 'runtime').resolve()):
        raise ValueError('Runtime must stay inside v0/runtime')
    db = runtime / 'carememory.sqlite'
    marker_path = runtime / 'ownership.json'
    expected_marker = {'purpose': 'carebridge-v0-synthetic', 'dataset_sha256': manifest['archive_sha256'], 'resident_id': profile['resident_id'], 'carememory_commit': lock['repositories']['carememory']['commit']}
    if db.exists() and (not marker_path.exists() or read_json(marker_path) != expected_marker):
        raise ValueError('Database is not owned by this baseline; refusing to change it')
    if db.exists():
        with closing(sqlite3.connect(db)) as conn:
            conn.row_factory = sqlite3.Row
            roster = conn.execute('SELECT resident_id, full_name, birth_date FROM residents').fetchall()
            if len(roster) != 1 or any(roster[0][key] != profile[key] for key in ('resident_id', 'full_name', 'birth_date')):
                raise ValueError('Existing database identity conflict; no data overwritten')
            existing = {r['observation_id']: dict(r) for r in conn.execute('SELECT observation_id, observed_at, caregiver_id, note FROM intakes')}
            for item in observations:
                old = existing.get(item['observation_id'])
                if old and any(old[key] != item.get(key) for key in ('observed_at', 'caregiver_id', 'note')):
                    raise ValueError('Existing source note differs; no data overwritten')
    runtime.mkdir(parents=True, exist_ok=True)
    source = workspace_path(lock['repositories']['carememory']['path'])
    spec = importlib.util.spec_from_file_location('carebridge_upstream_store', source / 'src/carememory/store.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    store = module.MemoryStore.connect(db)
    try:
        if store.count('residents') == 0:
            store.upsert_resident(profile)
        existing_ids = {r['observation_id'] for r in store.load_intakes()}
        inserted = 0
        for item in observations:
            if item['observation_id'] not in existing_ids:
                store.upsert_intake(item, resolve_status='pending')
                inserted += 1
        store.commit()
        counts = {key: store.count(key) for key in ('residents', 'intakes', 'events', 'facts', 'trends')}
    finally:
        store.close()
    write_json(marker_path, expected_marker)
    status = {'phase': 1, 'status': 'prepared', 'checked_at': datetime.now(timezone.utc).isoformat(), 'synthetic': True, 'mode': config['mode'], 'default_as_of': config['default_as_of'], 'resident': {'resident_id': profile['resident_id'], 'full_name': profile['full_name']}, 'source_repositories': sources, 'shared_data_verified_files': len(manifest['files']), 'storage': str(db.relative_to(WORKSPACE)), 'counts': counts, 'new_source_intakes': inserted, 'memory_processing_status': 'contains_persisted_events' if counts['events'] else 'no_formal_events', 'runtime_services_connected': None, 'service_status': 'check_live_api', 'rhythm_status': 'mock_history_available_runtime_not_connected'}
    write_json(runtime / 'baseline-status.json', status)
    return status


def main():
    parser = argparse.ArgumentParser(description='CareBridge V0：离线准备与检查')
    parser.add_argument('command', choices=['prepare', 'check', 'status'])
    parser.add_argument('--json', action='store_true', help='输出完整机器可读状态')
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            result = prepare()
        elif args.command == 'check':
            config, _, sources, manifest, profile, observations = inspect_baseline()
            result = {'status': 'verified', 'source_repositories': sources, 'shared_data_files': len(manifest['files']), 'resident_id': profile['resident_id'], 'source_intakes': len(observations), 'runtime_services_connected': None, 'service_status': 'check_live_api'}
        else:
            result = read_json(V0 / 'runtime/baseline-status.json')
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == 'check':
            print(f"源码与共享数据检查通过：3个仓库、{sum(r['verified_files'] for r in result['source_repositories'].values())}个源码文件、{result['shared_data_files']}个数据文件。")
        else:
            print(f"第一阶段联调基线已准备：{result['resident']['full_name']}（共享合成画像）。")
            print(f"护理历史原文：{result['counts']['intakes']}条，本次新增：{result['new_source_intakes']}条。")
            print('原始仓库与共享数据未改动，已有录入和记忆会保留。')
            print(f"当前持久事件：{result['counts']['events']}条；运行状态请在主平台查看。")
            print('打开应用：双击v0目录中的启动CareBridge.cmd。')
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError, sqlite3.Error) as error:
        print(f'准备失败：{error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
