"""Backfill CareMemory runtime database with historical garden, rhythm, and LLM-extracted nursing observations.

Operates strictly on data/runtime/<instance>/carememory.sqlite; never mutates data/datasets/.
Idempotent: existing events/intakes are preserved and not duplicated.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

PORTAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PORTAL_DIR))

import manage
import paths
from nursing import RESIDENT_ID, SCHEMA as NURSING_SCHEMA, auto_confirm_preference_facts

sys.path.insert(0, str(paths.CAREMEMORY_DIR / 'src'))
from carememory.deepseek import DeepSeekChatClient, DeepSeekConfig
from carememory.llm_extractor import DeepSeekEventExtractor
from carememory.llm_pipeline import LLMPipeline
from carememory.pipeline import build_daily_states
from carememory.store import MemoryStore

SHANGHAI = timezone(timedelta(hours=8))

AUX_SCHEMA = '''
CREATE TABLE IF NOT EXISTS v0_activity_memory (
 observation_id TEXT PRIMARY KEY REFERENCES intakes(observation_id),
 activity_id TEXT NOT NULL, source_activity_id TEXT NOT NULL UNIQUE,
 source_ref TEXT NOT NULL, content_hash TEXT NOT NULL, raw_json TEXT NOT NULL,
 normalized_json TEXT NOT NULL, event_ids_json TEXT NOT NULL, actor TEXT NOT NULL,
 occurred_at TEXT NOT NULL, confirmed_at TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v0_rhythm_runs (
 run_id TEXT PRIMARY KEY, resident_id TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v0_rhythm_trials (
 trial_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES v0_rhythm_runs(run_id),
 content_hash TEXT NOT NULL, raw_json TEXT NOT NULL,
 observation_id TEXT REFERENCES v0_nursing(observation_id),
 occurred_at TEXT NOT NULL, created_at TEXT NOT NULL
);
'''


def now_iso() -> str:
    return datetime.now(SHANGHAI).isoformat(timespec='seconds')


def _load_deepseek_client() -> DeepSeekChatClient:
    paths.load_root_env()
    config = manage.read_json(PORTAL_DIR / 'config/nursing-model.json')
    key = os.environ.get(config['api_key_environment'], '').strip()
    if not key:
        raise RuntimeError(f"未检测到 {config['api_key_environment']}，请先在根目录 .env 中配置 DeepSeek API Key")
    ds_cfg = DeepSeekConfig(
        api_key=key,
        base_url=os.environ.get('DEEPSEEK_BASE_URL', config['base_url']).strip().rstrip('/'),
        model=os.environ.get('DEEPSEEK_MODEL', config['model']).strip(),
        timeout_seconds=max(60, int(config.get('timeout_seconds', 45))),
        max_tokens=1600,
    )
    return DeepSeekChatClient(ds_cfg)


def backfill_garden(store: MemoryStore, source_dir: Path, display_name: str) -> int:
    sessions = json.loads((source_dir / '07_garden_care/garden_sessions.json').read_text(encoding='utf-8'))
    added = 0
    ts = now_iso()
    for sess in sessions:
        act_id = sess['activity_id']
        occurred = sess['activity_time']
        plant_name = (sess.get('input', {}).get('garden_context') or {}).get('plant_name') or '植物'
        planned_min = (sess.get('input', {}).get('session_context') or {}).get('planned_duration_min') or 15
        record = (sess.get('output') or {}).get('activity_record') or {}
        decision = record.get('elder_confirmed_decision') or '完成引导式园艺照料'
        facts = record.get('confirmed_activity_facts') or []
        summary = f"{decision}；{'；'.join(facts[:2])}" if facts else decision
        note = f"园艺共护（{plant_name}）：{summary}"
        obs_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'backfill:plantcog:intake:{act_id}'))
        event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'backfill:plantcog:event:{act_id}'))
        source_ref = f'plantcog:session_support:{act_id}'

        store.upsert_intake({
            'observation_id': obs_id,
            'resident_id': RESIDENT_ID,
            'observed_at': occurred,
            'caregiver_id': (sess.get('input', {}).get('participant_context') or {}).get('caregiver_id') or 'caregiver_garden',
            'modality': 'text',
            'note': note,
            'source_kind': 'plantcog_backfill',
            'synthetic': True,
        }, resolve_status='resolved')
        store.replace_mentions(obs_id, [{
            'resident_id': RESIDENT_ID,
            'display_name': display_name,
            'source_excerpt': note[:80],
            'note_slice': note,
            'confidence': 1.0,
        }])
        event = {
            'memory_id': event_id,
            'resident_id': RESIDENT_ID,
            'occurred_at': occurred,
            'category': 'activity',
            'predicate': f'园艺共护 · {plant_name}',
            'value': summary[:200],
            'source_excerpt': note[:200],
            'source_observation_ids': [obs_id],
            'confidence': 1.0,
            'status': 'human_confirmed',
        }
        store.upsert_event(event)
        normalized = {
            'activity_id': act_id,
            'plant_name': plant_name,
            'duration_minutes': planned_min,
            'included_in_daily_activity_minutes': True,
            'occurred_at': occurred,
            'participation_summary': summary,
        }
        content_hash = hashlib.sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        store.execute(
            '''INSERT OR IGNORE INTO v0_activity_memory
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
            (obs_id, act_id, act_id, source_ref, content_hash,
             json.dumps(sess, ensure_ascii=False), json.dumps(normalized, ensure_ascii=False),
             json.dumps([event_id]), '值班护工', occurred, occurred, ts),
        )
        added += 1
    return added


def backfill_rhythm(store: MemoryStore, source_dir: Path, display_name: str) -> int:
    sessions = json.loads((source_dir / '06_rhythm_hand_heal/rhythm_hand_heal_sessions.json').read_text(encoding='utf-8'))
    added = 0
    ts = now_iso()
    run_id = 'backfill_rhythm_run_v21'
    store.execute('INSERT OR IGNORE INTO v0_rhythm_runs VALUES(?,?,?,?)', (run_id, RESIDENT_ID, '值班护工', ts))
    for sess in sessions:
        sid = sess['session_id']
        occurred = sess['started_at']
        out = sess.get('output') or {}
        dur_s = int(out.get('training_duration_s') or 0)
        acc = out.get('overall_accuracy')
        acc_str = f'{round(acc * 100)}%' if isinstance(acc, (int, float)) else '已记录'
        care_note = (sess.get('care_context') or {}).get('note') or ''
        summary = f"训练 {dur_s // 60}分{dur_s % 60}秒，总体准确率 {acc_str}" + (f"；{care_note}" if care_note else '')
        note = f"节奏手愈训练：{summary}"
        obs_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'backfill:rhythm:intake:{sid}'))
        event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'backfill:rhythm:event:{sid}'))

        store.upsert_intake({
            'observation_id': obs_id,
            'resident_id': RESIDENT_ID,
            'observed_at': occurred,
            'caregiver_id': 'caregiver_rhythm',
            'modality': 'text',
            'note': note,
            'source_kind': 'rhythm_backfill',
            'synthetic': True,
        }, resolve_status='resolved')
        store.replace_mentions(obs_id, [{
            'resident_id': RESIDENT_ID,
            'display_name': display_name,
            'source_excerpt': note[:80],
            'note_slice': note,
            'confidence': 1.0,
        }])
        event = {
            'memory_id': event_id,
            'resident_id': RESIDENT_ID,
            'occurred_at': occurred,
            'category': 'activity',
            'predicate': '节奏手愈训练',
            'value': summary[:200],
            'source_excerpt': note[:200],
            'source_observation_ids': [obs_id],
            'confidence': 1.0,
            'status': 'human_confirmed',
        }
        store.upsert_event(event)
        req_hash = hashlib.sha256(sid.encode()).hexdigest()
        store.execute(
            '''INSERT OR IGNORE INTO v0_nursing
               (observation_id, resident_id, idempotency_key, request_hash, caregiver_label,
                stage, revision, draft_json, draft_origin, model, created_at, updated_at,
                confirmed_at, confirmed_revision, confirmation_json)
               VALUES(?,?,?,?,?,'confirmed',1,?,'rhythm_hand_heal','backfill',?,?,?,1,'{}')''',
            (obs_id, RESIDENT_ID, f'backfill:rhythm:{sid}', req_hash, '值班护工',
             json.dumps([event], ensure_ascii=False), occurred, ts, occurred),
        )
        raw_trial = {
            'trial_id': sid,
            'duration_ms': dur_s * 1000,
            'included_in_daily_activity_minutes': True,
            'overall_accuracy': acc,
        }
        store.execute(
            'INSERT OR IGNORE INTO v0_rhythm_trials VALUES(?,?,?,?,?,?,?)',
            (sid, run_id, req_hash, json.dumps(raw_trial, ensure_ascii=False), obs_id, occurred, ts),
        )
        added += 1
    return added


def backfill_nursing_observations_llm(store: MemoryStore, client: DeepSeekChatClient, source_dir: Path) -> int:
    observations = [
        json.loads(line)
        for line in (source_dir / '04_carememory/observations.jsonl').read_text(encoding='utf-8').splitlines()
        if line.strip()
    ]
    existing_obs_with_events = set()
    for ev in store.load_events():
        for oid in ev.get('source_observation_ids') or []:
            existing_obs_with_events.add(oid)

    todo = [obs for obs in observations if obs['observation_id'] not in existing_obs_with_events]
    if not todo:
        print('[backfill] 所有历史护理观察均已抽取事件，跳过重复抽取。', flush=True)
        return 0

    print(f'[backfill] 正在使用 DeepSeek 抽取 {len(todo)} 条历史护理观察…', flush=True)
    extractor = DeepSeekEventExtractor(client)
    extracted_count = 0

    def extract_one(obs):
        obs_with_res = {**obs, 'resident_id': RESIDENT_ID}
        events = extractor.extract(obs_with_res)
        return obs, events

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(extract_one, obs) for obs in todo]
        for idx, fut in enumerate(as_completed(futures), 1):
            obs, events = fut.result()
            obs_id = obs['observation_id']
            if not events:
                excerpt = (obs.get('note') or '').strip()[:200]
                events = [{
                    'resident_id': RESIDENT_ID,
                    'occurred_at': obs['observed_at'],
                    'category': 'care_delivery',
                    'predicate': '护工交班观察',
                    'value': excerpt[:120],
                    'source_excerpt': excerpt,
                    'source_observation_ids': [obs_id],
                    'confidence': 0.9,
                }]
            for ev_idx, ev in enumerate(events):
                ev['memory_id'] = str(uuid.uuid5(uuid.NAMESPACE_URL, f'backfill:obs:{obs_id}:{ev_idx}'))
                ev['resident_id'] = RESIDENT_ID
                ev['status'] = 'human_confirmed'
                ev['source_observation_ids'] = [obs_id]
                store.upsert_event(ev)
                extracted_count += 1
            if idx % 5 == 0 or idx == len(todo):
                store.commit()
                print(f'[backfill] 抽取进度 {idx}/{len(todo)}（累计写入 {extracted_count} 条事件）', flush=True)
    return extracted_count


def rebuild_daily_states_and_consolidate(store: MemoryStore, client: DeepSeekChatClient, runtime_dir: Path, as_of: str):
    all_events = [e for e in store.load_events() if e.get('resident_id') == RESIDENT_ID]
    days = sorted({str(e.get('occurred_at') or '')[:10] for e in all_events if e.get('occurred_at')})
    state_count = 0
    for day in days:
        day_events = [e for e in all_events if str(e.get('occurred_at') or '')[:10] == day]
        states = build_daily_states([], [], day_events)
        for st in states:
            store.upsert_daily_state(st)
            state_count += 1
    store.commit()
    print(f'[backfill] 已重建 {state_count} 份日记忆（daily_states）。', flush=True)

    run_dir = runtime_dir / 'carememory-pipeline'
    run_dir.mkdir(parents=True, exist_ok=True)
    profiles = store.load_residents(as_of=as_of)
    observations = store.load_intakes()
    pipeline = LLMPipeline(client, store=store)
    manifest = _load_manifest(run_dir)
    consolidate_facts_windowed(store, pipeline, run_dir, manifest, end=as_of)
    facts = store.load_facts()
    print(f'[backfill] 正在生成跨日趋势与当班建议（run_reflect）…', flush=True)
    pipeline.run_reflect(profiles, observations, all_events, facts, run_dir, manifest, resume=False)
    store.commit()


def _load_manifest(run_dir: Path) -> dict:
    path = run_dir / 'run_manifest.json'
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                data.setdefault('stages', {})
                return data
        except json.JSONDecodeError:
            pass
    return {'stages': {}}


def reset_fact_candidates(store: MemoryStore, run_dir: Path) -> None:
    facts = store.load_facts()
    keep = [f for f in facts if f.get('status') not in {'candidate', 'contested'}]
    store.replace_facts_and_clusters(keep, store.load_fact_clusters())
    store.commit()
    (run_dir / 'llm_fact_window_state.json').write_text('{}\n', encoding='utf-8')
    print(f'[backfill] 已清除 {len(facts) - len(keep)} 条未确认的候选事实，并重置长期习惯整理进度。', flush=True)


def consolidate_facts_windowed(store: MemoryStore, pipeline: LLMPipeline, run_dir: Path, manifest: dict, *, end: str) -> None:
    """按 12 天一个窗口从最早事件推进到 end，逐窗巩固长期事实。

    run_facts 以传入事件里最晚的日期作为截止日、首次只看 12 天，所以必须分批喂入事件，
    否则晚于 end 的零星新记录会让历史窗口永远不满足“≥2 天、跨度 ≥3 天”而被跳过。
    resume=True 保留库里已有事实（含护工手动写入的偏好），并沿用窗口进度，可重复执行。
    """
    from carememory.llm_pipeline import FIRST_WINDOW_MAX_DAYS

    all_events = [e for e in store.load_events() if e.get('resident_id') == RESIDENT_ID and str(e.get('occurred_at') or '')[:10] <= end]
    if not all_events:
        return
    days = sorted({str(e['occurred_at'])[:10] for e in all_events})
    first, last = datetime.fromisoformat(days[0]).date(), datetime.fromisoformat(min(days[-1], end)).date()
    cutoffs = []
    cursor = first + timedelta(days=FIRST_WINDOW_MAX_DAYS - 1)
    while cursor < last:
        cutoffs.append(cursor.isoformat())
        cursor += timedelta(days=FIRST_WINDOW_MAX_DAYS)
    cutoffs.append(last.isoformat())
    profiles = store.load_residents(as_of=end)
    observations = store.load_intakes()
    total_confirmed = 0
    for idx, cutoff in enumerate(cutoffs, 1):
        window_events = [e for e in all_events if str(e['occurred_at'])[:10] <= cutoff]
        print(f'[backfill] 长期习惯整理 {idx}/{len(cutoffs)}：截至 {cutoff}（{len(window_events)} 条事件）…', flush=True)
        pipeline.run_facts(profiles, observations, window_events, run_dir, manifest, resume=True)
        total_confirmed += auto_confirm_preference_facts(store)
    facts = [f for f in store.load_facts() if f.get('resident_id') == RESIDENT_ID]
    pref = sum(1 for f in facts if f.get('fact_type') == 'preference' and f.get('status') == 'confirmed')
    print(f'[backfill] 长期事实共 {len(facts)} 条（已生效偏好 {pref} 条，本次自动生效 {total_confirmed} 条）。', flush=True)


def main():
    parser = argparse.ArgumentParser(description='使用 DeepSeek 回填 6-8 月园艺/节奏/护理观察到运行态 CareMemory')
    parser.add_argument('--as-of', default='2026-08-30', help='长期事实、趋势与建议巩固的截止日期（默认 2026-08-30）')
    parser.add_argument('--facts-only', action='store_true', help='只按窗口补跑长期事实（偏好等），不重新回填事件与趋势')
    parser.add_argument('--reset-fact-candidates', action='store_true', help='补跑前清掉 AI 生成、尚未确认的候选事实并重置窗口进度（保留已生效事实与手动偏好）')
    args = parser.parse_args()

    runtime_dir = paths.runtime_dir()
    db_path = runtime_dir / 'carememory.sqlite'
    if not db_path.is_file():
        manage.prepare(runtime_dir)

    source_dir = paths.dataset_source_dir()
    client = _load_deepseek_client()

    store = MemoryStore.connect(db_path)
    try:
        store.conn.executescript(NURSING_SCHEMA)
        store.conn.executescript(AUX_SCHEMA)
        if args.facts_only:
            run_dir = runtime_dir / 'carememory-pipeline'
            run_dir.mkdir(parents=True, exist_ok=True)
            if args.reset_fact_candidates:
                reset_fact_candidates(store, run_dir)
            consolidate_facts_windowed(store, LLMPipeline(client, store=store), run_dir, _load_manifest(run_dir), end=args.as_of)
            return
        profiles = store.load_residents()
        display_name = (profiles[0].get('form_of_address') or profiles[0].get('full_name') or '王奶奶') if profiles else '王奶奶'

        g_cnt = backfill_garden(store, source_dir, display_name)
        print(f'[backfill] 已写入历史园艺共护事件：{g_cnt} 条', flush=True)
        r_cnt = backfill_rhythm(store, source_dir, display_name)
        print(f'[backfill] 已写入历史节奏手愈事件：{r_cnt} 条', flush=True)
        store.commit()

        o_cnt = backfill_nursing_observations_llm(store, client, source_dir)
        print(f'[backfill] 本次新抽取护理观察事件：{o_cnt} 条', flush=True)

        rebuild_daily_states_and_consolidate(store, client, runtime_dir, as_of=args.as_of)

        counts = {t: store.count(t) for t in ('residents', 'intakes', 'events', 'daily_states', 'facts', 'trends', 'follow_ups')}
        print(f'[backfill] 完成！当前 CareMemory 数据量：{counts}', flush=True)
    finally:
        store.close()


if __name__ == '__main__':
    main()
