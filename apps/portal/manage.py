"""Offline baseline preparation & dataset validation. No network, model calls or source mutations."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import paths

WORKSPACE = paths.REPO_ROOT
V0 = paths.PORTAL_ROOT
RUNTIME_ROOT = paths.RUNTIMES_ROOT


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def workspace_path(relative):
    return paths.workspace_path(relative)


def file_digest(data, entry):
    if 'sha256' in entry:
        return hashlib.sha256(data).hexdigest(), entry['sha256']
    digest = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
    return digest, entry['blob_sha']


def manifest_bytes_match(data, entry):
    digest, expected = file_digest(data, entry)
    if digest != expected:
        return False
    if 'bytes' in entry and entry['bytes'] != len(data):
        return False
    return True


def repair_crlf_to_locked_bytes(path, data, entry):
    """Windows checkouts may expand LF snapshots to CRLF; restore locked LF bytes when that is the only drift."""
    if b'\r\n' not in data:
        return data
    normalized = data.replace(b'\r\n', b'\n')
    if not manifest_bytes_match(normalized, entry):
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
        if manifest_bytes_match(data, entry):
            continue
        # The locked manifest for several CSVs is the CRLF form, while git stores LF.
        if repair_crlf and b'\r\n' not in data:
            crlf = data.replace(b'\n', b'\r\n')
            if manifest_bytes_match(crlf, entry):
                continue
        raise ValueError(f'Dataset file changed; review before using: {path}')


def verify_local_modules():
    required = {
        'carememory': paths.CAREMEMORY_DIR / 'src/carememory/store.py',
        'health_plan': paths.HEALTH_PLAN_DIR / 'server.js',
        'plantcog': paths.PLANTCOG_DIR / 'server/index.js',
        'rhythm_hand_heal': paths.RHYTHM_DIR / 'js/carebridge-bridge.js',
    }
    modules = {}
    for key, entry_file in required.items():
        if not entry_file.is_file():
            raise ValueError(f'Missing module entrypoint for {key}: {entry_file}')
        modules[key] = {'path': str(entry_file.parent.relative_to(WORKSPACE)), 'ready': True}
    return modules


def inspect_baseline(dataset=None):
    modules = verify_local_modules()
    ds_dir = paths.dataset_dir(dataset)
    ds_meta = paths.dataset_config(ds_dir)
    source_dir = (ds_dir / ds_meta.get('source_dir', 'source')).resolve()
    manifest_name = ds_meta.get('source_manifest', 'source-manifest.json')
    manifest_path = ds_dir / manifest_name
    manifest = read_json(manifest_path) if manifest_path.is_file() else {'archive_sha256': ds_meta['dataset_id'], 'files': []}
    if manifest.get('files'):
        verify_files(source_dir, manifest['files'], repair_crlf=True)
    profiles = read_json(source_dir / '04_carememory/profiles.json')
    master = read_json(source_dir / '01_core_profile/resident_master.json')
    if len(profiles) != 1 or profiles[0]['resident_id'] != ds_meta['canonical_resident_id']:
        raise ValueError('Shared roster identity mismatch')
    for key in ('resident_id', 'full_name', 'birth_date', 'room', 'bed'):
        if profiles[0][key] != master[key]:
            raise ValueError(f'Conflicting profile field: {key}')
    observations = [
        json.loads(s)
        for s in (source_dir / '04_carememory/observations.jsonl').read_text(encoding='utf-8').splitlines()
        if s.strip()
    ]
    if len({r['observation_id'] for r in observations}) != len(observations):
        raise ValueError('Duplicate source observation IDs')
    return ds_meta, modules, manifest, profiles[0], observations


def prepare(runtime_dir=None, dataset=None):
    ds_meta, modules, manifest, profile, observations = inspect_baseline(dataset)
    runtime = Path(runtime_dir).resolve() if runtime_dir else paths.runtime_dir()
    if not runtime.is_relative_to(RUNTIME_ROOT.resolve()):
        raise ValueError('Runtime must stay inside data/runtime')
    db = runtime / 'carememory.sqlite'
    marker_path = runtime / 'ownership.json'
    expected_marker = {
        'purpose': 'carebridge-runtime',
        'dataset_id': ds_meta['dataset_id'],
        'dataset_sha256': manifest.get('archive_sha256', ds_meta['dataset_id']),
        'resident_id': profile['resident_id'],
    }
    if db.exists() and (not marker_path.exists() or read_json(marker_path) != expected_marker):
        raise ValueError('Database is not owned by this baseline; refusing to change it')
    if db.exists():
        with closing(sqlite3.connect(db)) as conn:
            conn.row_factory = sqlite3.Row
            roster = conn.execute('SELECT resident_id, full_name, birth_date FROM residents').fetchall()
            if len(roster) != 1 or any(roster[0][key] != profile[key] for key in ('resident_id', 'full_name', 'birth_date')):
                raise ValueError('Existing database identity conflict; no data overwritten')
            existing = {
                r['observation_id']: dict(r)
                for r in conn.execute('SELECT observation_id, observed_at, caregiver_id, note FROM intakes')
            }
            for item in observations:
                old = existing.get(item['observation_id'])
                if old and any(old[key] != item.get(key) for key in ('observed_at', 'caregiver_id', 'note')):
                    raise ValueError('Existing source note differs; no data overwritten')
    runtime.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location('carebridge_upstream_store', paths.CAREMEMORY_DIR / 'src/carememory/store.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    store = module.MemoryStore.connect(db)
    try:
        if store.count('residents') == 0:
            store.upsert_resident(profile)
        existing_ids = {r['observation_id'] for r in store.load_intakes()}
        inserted = 0
        display_name = profile.get('form_of_address') or profile.get('full_name') or '长者'
        for item in observations:
            obs_id = item['observation_id']
            if obs_id not in existing_ids:
                store.upsert_intake(item, resolve_status='resolved')
                store.replace_mentions(obs_id, [{
                    'resident_id': profile['resident_id'],
                    'display_name': display_name,
                    'source_excerpt': (item.get('note') or '')[:80],
                    'note_slice': item.get('note') or '',
                    'confidence': 1.0,
                }])
                inserted += 1
        # Backfill pending dataset intakes that belong to the canonical resident.
        pending_rows = store.execute(
            "SELECT observation_id, note FROM intakes WHERE resolve_status='pending'"
        ).fetchall()
        for pending in pending_rows:
            has_mention = store.execute(
                'SELECT 1 FROM intake_mentions WHERE observation_id=?', (pending['observation_id'],)
            ).fetchone()
            if not has_mention:
                store.replace_mentions(pending['observation_id'], [{
                    'resident_id': profile['resident_id'],
                    'display_name': display_name,
                    'source_excerpt': (pending['note'] or '')[:80],
                    'note_slice': pending['note'] or '',
                    'confidence': 1.0,
                }])
            store.execute(
                "UPDATE intakes SET resolve_status='resolved' WHERE observation_id=?",
                (pending['observation_id'],),
            )
        store.commit()
        counts = {key: store.count(key) for key in ('residents', 'intakes', 'events', 'facts', 'trends')}
    finally:
        store.close()
    write_json(marker_path, expected_marker)
    status = {
        'status': 'prepared',
        'checked_at': datetime.now(timezone.utc).isoformat(),
        'synthetic': ds_meta.get('synthetic', True),
        'dataset_id': ds_meta['dataset_id'],
        'mode': ds_meta.get('mode', 'historical_synthetic_replay'),
        'default_as_of': ds_meta['default_as_of'],
        'resident': {'resident_id': profile['resident_id'], 'full_name': profile['full_name']},
        'modules': modules,
        'shared_data_verified_files': len(manifest.get('files', [])),
        'storage': str(db.relative_to(WORKSPACE)),
        'counts': counts,
        'new_source_intakes': inserted,
        'memory_processing_status': 'contains_persisted_events' if counts['events'] else 'no_formal_events',
        'runtime_services_connected': None,
        'service_status': 'check_live_api',
    }
    write_json(runtime / 'baseline-status.json', status)
    return status


def main():
    parser = argparse.ArgumentParser(description='CareBridge：数据实例准备与校验')
    parser.add_argument('command', choices=['prepare', 'check', 'status'])
    parser.add_argument('--dataset', help='数据集名称或目录（默认读 app.json）')
    parser.add_argument('--instance', help='运行态实例名称（默认 default）')
    parser.add_argument('--json', action='store_true', help='输出完整机器可读状态')
    args = parser.parse_args()
    if args.dataset:
        os.environ['CAREBRIDGE_DATASET_DIR'] = str(paths.dataset_dir(args.dataset))
    if args.instance:
        os.environ['CAREBRIDGE_RUNTIME_DIR'] = str(paths.runtime_dir(args.instance))
    try:
        if args.command == 'prepare':
            result = prepare()
        elif args.command == 'check':
            ds_meta, modules, manifest, profile, observations = inspect_baseline()
            result = {
                'status': 'verified',
                'dataset_id': ds_meta['dataset_id'],
                'modules': modules,
                'shared_data_files': len(manifest.get('files', [])),
                'resident_id': profile['resident_id'],
                'source_intakes': len(observations),
                'runtime_services_connected': None,
                'service_status': 'check_live_api',
            }
        else:
            result = read_json(paths.runtime_dir() / 'baseline-status.json')
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == 'check':
            print(f"模块与数据集检查通过：{len(result['modules'])}个模块、数据集 {result['dataset_id']}（{result['shared_data_files']}个校验文件）。")
        else:
            print(f"数据实例已准备：{result['resident']['full_name']}（数据集：{result['dataset_id']}）。")
            print(f"护理历史原文：{result['counts']['intakes']}条，本次新增：{result['new_source_intakes']}条。")
            print(f"运行数据目录：{Path(result['storage']).parent}；已有录入和记忆会保留。")
            print(f"当前持久事件：{result['counts']['events']}条；运行状态请在主平台查看。")
            print('打开应用：运行 scripts/start.cmd 或 python apps/portal/launch.py。')
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError, sqlite3.Error) as error:
        print(f'准备失败：{error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
