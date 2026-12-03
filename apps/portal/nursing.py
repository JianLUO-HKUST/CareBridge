"""Review boundary around the pinned CareMemory extractor and persistent store.

Only confirmation writes events/daily states. Candidate revisions and raw notes
are durable separately; no fixture answers or automatic fact promotion.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import manage
import paths

SHANGHAI = timezone(timedelta(hours=8))
RESIDENT_ID = paths.canonical_resident_id()
ROOT = paths.PORTAL_ROOT
# Direct import of first-party CareMemory module.
SOURCE = paths.CAREMEMORY_DIR
sys.path.insert(0, str(SOURCE / 'src'))
from carememory.deepseek import DeepSeekChatClient, DeepSeekConfig
from carememory.fact_review import (
    apply_confirm,
    apply_reject,
    apply_supersede_rows,
    find_by,
    pending_facts as filter_pending_facts,
    save_facts_and_clusters,
)
from carememory.llm_extractor import DeepSeekEventExtractor, EVENT_CATEGORIES
from carememory.llm_pipeline import LLMPipeline
from carememory.mention_resolver import resolve_mentions_local
from carememory.pipeline import build_daily_states
from carememory.store import MemoryStore

CATEGORY_ZH = {
    'activity': '活动',
    'health': '健康观察',
    'sleep': '睡眠',
    'social': '社交',
    'mood_signal': '情绪与参与',
    'care_delivery': '照护记录',
    'context': '环境情境',
}

DIMENSION_ZH = {
    'activity': '活动参与',
    'health': '进食与健康',
    'sleep': '睡眠作息',
    'social': '社交互动',
    'mood': '情绪与参与',
    'mood_signal': '情绪与参与',
    'care_delivery': '照护记录',
}

FACT_STATUS_ZH = {
    'candidate': '待确认',
    'confirmed': '已确认',
    'contested': '存在冲突',
    'rejected': '已驳回',
    'superseded': '已取代',
}

HANDOFF_SUMMARY_PROMPT = '''你是养老机构专业照护交班助手。请严格依据护工记录原文与已抽取的照护要点，生成简洁、真实、可直接用于护工交班协作的中文摘要。
要求：
1. 严禁编造原文未提及的数值、症状或医疗诊断；不确定之处写“待核实”。
2. 返回严格 JSON 对象，仅包含以下字段：
   - status_text: 字符串，1-2 句概括本次整体状况。
   - key_changes: 字符串数组（0-5 条），列出本次值得关注的变化或异常；无明显变化可返回空数组。
   - completed: 字符串数组（1-6 条），列出已完成或已观察到的照护事项。
   - pending: 字符串数组（1-5 条），列出下一班护工需要继续跟进或观察的事项。
   - tips: 字符串数组（0-3 条），结合长者偏好给出温和实用的照护提醒。'''


def now():
    return datetime.now(SHANGHAI).isoformat(timespec='seconds')


def latest_day():
    return datetime.now(SHANGHAI).date().isoformat()


class WorkflowError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


SCHEMA = '''
CREATE TABLE IF NOT EXISTS v0_nursing (
 observation_id TEXT PRIMARY KEY REFERENCES intakes(observation_id),
 resident_id TEXT NOT NULL REFERENCES residents(resident_id),
 idempotency_key TEXT NOT NULL UNIQUE, request_hash TEXT NOT NULL,
 caregiver_label TEXT NOT NULL, stage TEXT NOT NULL, revision INTEGER NOT NULL,
 draft_json TEXT NOT NULL DEFAULT '[]', draft_origin TEXT, model TEXT,
 error_code TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 confirmed_at TEXT, confirmed_revision INTEGER, confirmation_json TEXT
);
CREATE TABLE IF NOT EXISTS v0_nursing_revisions (
 observation_id TEXT NOT NULL REFERENCES v0_nursing(observation_id),
 revision INTEGER NOT NULL, events_json TEXT NOT NULL, origin TEXT NOT NULL,
 model TEXT, created_at TEXT NOT NULL,
 PRIMARY KEY(observation_id, revision)
);
CREATE TABLE IF NOT EXISTS v0_nursing_summaries (
 observation_id TEXT PRIMARY KEY REFERENCES v0_nursing(observation_id),
 summary_json TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
'''


class NursingService:
    def __init__(self, db=None, extractor=None, consolidation_client=None):
        self.db = Path(db or paths.runtime_dir() / 'carememory.sqlite').resolve()
        if not self.db.is_relative_to(paths.RUNTIMES_ROOT.resolve()):
            raise WorkflowError('护理数据库必须位于独立运行目录')
        marker = self.db.parent / 'ownership.json'
        expected_resident = paths.canonical_resident_id()
        if not self.db.is_file() or not marker.is_file() or manage.read_json(marker).get('resident_id') != expected_resident:
            raise WorkflowError('请先准备独立数据实例')
        # One owner recovers interrupted jobs; readers/tests cannot reset live jobs.
        self.owner_lock = (self.db.parent / 'nursing-owner.lock').open('a+b')
        self.owner_lock.seek(0)
        self.owner_lock.write(b'0')
        self.owner_lock.flush()
        self.owner_lock.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.owner_lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.owner_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.owner_lock.close()
            raise WorkflowError('这份护理数据库已在使用，请先关闭已有启动窗口', 409)
        self.extractor = extractor
        self.consolidation_client = consolidation_client
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='carebridge-extract')
        self.pipeline_dir = self.db.parent / 'carememory-pipeline'
        self.pipeline_dir.mkdir(parents=True, exist_ok=True)
        self._consolidation_state = 'idle'
        with self.store() as store:
            store.conn.executescript(SCHEMA)
            # A stopped extraction never silently becomes a successful draft.
            store.execute("UPDATE v0_nursing SET stage='extraction_failed',error_code='interrupted',revision=revision+1,updated_at=? WHERE stage='extracting'", (now(),))
            store.commit()

    @contextmanager
    def store(self):
        store = MemoryStore.connect(self.db)
        try:
            yield store
        except BaseException:
            store.conn.rollback()
            raise
        finally:
            store.close()

    def close(self):
        # In-flight bounded model requests finish before releasing the DB owner.
        self.pool.shutdown(wait=True, cancel_futures=True)
        if not self.owner_lock.closed:
            self.owner_lock.close()

    def _deepseek_config(self):
        paths.load_root_env()
        config = manage.read_json(ROOT / 'config/nursing-model.json')
        key = os.environ.get(config['api_key_environment'], '').strip()
        if key:
            return DeepSeekConfig(
                api_key=key,
                base_url=os.environ.get('DEEPSEEK_BASE_URL', config['base_url']).strip().rstrip('/'),
                model=os.environ.get('DEEPSEEK_MODEL', config['model']).strip(),
                timeout_seconds=config['timeout_seconds'],
                max_tokens=1200,
            ), 'env'
        local_toml = paths.CAREMEMORY_DIR / 'config/deepseek.local.toml'
        if local_toml.is_file():
            try:
                loaded = DeepSeekConfig.load(local_toml)
                if loaded.api_key:
                    return loaded, 'carememory_toml'
            except Exception:
                pass
        return None, None

    def _chat_client(self):
        if self.consolidation_client is not None:
            return self.consolidation_client
        ds_config, _ = self._deepseek_config()
        if ds_config is None:
            return None
        return DeepSeekChatClient(ds_config)

    def model_info(self):
        config = manage.read_json(ROOT / 'config/nursing-model.json')
        ds_config, source = self._deepseek_config()
        configured = bool(self.extractor or ds_config is not None)
        return {
            'configured': configured,
            'provider': config['provider'],
            'model': ds_config.model if ds_config else config['model'],
            'source': 'injected' if self.extractor else (source or 'unconfigured'),
        }

    def _extractor(self):
        if self.extractor:
            return self.extractor
        ds_config, _ = self._deepseek_config()
        if ds_config is None:
            raise WorkflowError('尚未配置模型', 503)
        return DeepSeekEventExtractor(DeepSeekChatClient(ds_config))

    def _resident_profile(self, store):
        residents = store.load_residents()
        for person in residents:
            if person.get('resident_id') == RESIDENT_ID:
                return person
        return residents[0] if residents else {
            'resident_id': RESIDENT_ID,
            'full_name': '王桂芳',
            'form_of_address': '王奶奶',
            'room': '207',
            'bed': 'A',
            'preferences': [],
        }

    @staticmethod
    def _row(store, observation_id):
        row = store.execute('''SELECT n.*,i.note,i.observed_at,i.synthetic,i.interactive,s.summary_json
          FROM v0_nursing n
          JOIN intakes i USING(observation_id)
          LEFT JOIN v0_nursing_summaries s USING(observation_id)
          WHERE n.observation_id=?''', (observation_id,)).fetchone()
        if not row:
            raise WorkflowError('未找到这条护理记录', 404)
        return dict(row)

    def build_summary_draft(self, row, events=None, resident=None, sources=None):
        events = events if events is not None else json.loads(row.get('draft_json') or '[]')
        if resident is None:
            with self.store() as store:
                resident = self._resident_profile(store)
        display_name = resident.get('form_of_address') or resident.get('full_name') or '长者'
        full_name = resident.get('full_name') or display_name
        room = resident.get('room') or ''
        bed = resident.get('bed') or ''
        room_bed = ' '.join(x for x in (room, bed) if x) or '院内档案'
        note = (row.get('note') or '').strip()
        observed_at = (row.get('observed_at') or '')[:16].replace('T', ' ')
        caregiver = row.get('caregiver_label') or '当班护工'
        source_labels = list(sources) if sources else ['文字']
        completed = []
        key_changes = []
        for event in events:
            cat = CATEGORY_ZH.get(event.get('category'), '照护观察')
            text = f"{cat}：{event.get('predicate')}（{event.get('value')}）"
            completed.append(text)
            if event.get('polarity') in {'concerning', 'care_gap'} or event.get('category') in {'health', 'sleep', 'mood_signal'}:
                key_changes.append(str(event.get('source_excerpt') or event.get('value')))
        if not completed:
            lines = [line.strip() for line in note.splitlines() if line.strip() and not line.strip().startswith('【')]
            completed = lines[:4] or ([note[:120]] if note else ['已记录当班护理观察'])
        if not key_changes and events:
            key_changes = [str(e.get('source_excerpt') or e.get('predicate')) for e in events[:3]]
        prefs = resident.get('preferences') or []
        tips = []
        if prefs:
            tips.append(f"{display_name}偏好「{'、'.join(str(p) for p in prefs[:2])}」，交接时可顺势沟通引导。")
        overall = f"已记录{display_name}本次照护观察（共整理 {len(events)} 条要点），请确认后发布至历史护理记录。" if events else f"已保存{display_name}的原始护理观察，可直接发布至历史护理记录或补充细节。"
        return {
            'basic_info': {
                'observed_at': observed_at,
                'caregiver_label': caregiver,
                'resident_name': f'{display_name}（{full_name}）' if full_name != display_name else display_name,
                'room_bed': room_bed,
                'sources': source_labels,
            },
            'status_text': overall,
            'key_changes': key_changes[:5],
            'completed': completed[:6],
            'pending': ['下一班继续按计划巡视，关注进食、饮水与情绪变化'],
            'tips': tips[:3],
            'residents': [{'resident_id': resident.get('resident_id', RESIDENT_ID), 'display_name': display_name}],
        }

    def _generate_summary_draft(self, row, events, resident):
        fallback = self.build_summary_draft(row, events=events, resident=resident)
        client = self._chat_client()
        if client is None:
            return fallback
        try:
            payload = {
                'basic_info': fallback['basic_info'],
                'preferences': resident.get('preferences') or [],
                'note': row.get('note', ''),
                'events': [
                    {'category': e.get('category'), 'predicate': e.get('predicate'), 'value': e.get('value'), 'source_excerpt': e.get('source_excerpt')}
                    for e in events
                ],
            }
            data = client.complete_json([
                {'role': 'system', 'content': HANDOFF_SUMMARY_PROMPT},
                {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)},
            ], max_tokens=700)
            if not isinstance(data, dict):
                return fallback
            out = dict(fallback)
            if isinstance(data.get('status_text'), str) and data['status_text'].strip():
                out['status_text'] = data['status_text'].strip()[:300]
            for key, limit in (('key_changes', 5), ('completed', 6), ('pending', 5), ('tips', 3)):
                val = data.get(key)
                if isinstance(val, list):
                    cleaned = [str(x).strip()[:200] for x in val if isinstance(x, str) and x.strip()]
                    if cleaned or key == 'key_changes':
                        out[key] = cleaned[:limit]
            return out
        except Exception:
            return fallback

    def _public(self, row):
        result = {key: row[key] for key in ('observation_id', 'resident_id', 'caregiver_label', 'stage', 'revision', 'draft_origin', 'model', 'created_at', 'updated_at', 'confirmed_at', 'observed_at', 'note')}
        result['events'] = json.loads(row['draft_json'])
        result['confirmation'] = json.loads(row['confirmation_json']) if row['confirmation_json'] else None
        result['summary_draft'] = json.loads(row['summary_json']) if row.get('summary_json') else self.build_summary_draft(row, events=result['events'])
        result['published'] = row['stage'] == 'confirmed'
        result['source_ref'] = 'carememory:intake:' + row['observation_id']
        result['synthetic'] = True
        result['error'] = {
            'not_configured': '原文已保存，模型尚未配置。可直接发布或人工整理。',
            'model_failed': '原文已保存，本次AI整理未完成。可重试、直接发布或人工整理。',
            'no_evidence': '原文已保存，未获得通过证据校验的草稿。可补充描述、直接发布或人工整理。',
            'interrupted': '上次整理被中断，原文已保存。可重试或人工整理。'
        }.get(row['error_code'])
        return result

    def get(self, observation_id, as_of=None):
        with self.store() as store:
            row = self._row(store, observation_id)
            if as_of and row['observed_at'][:10] > as_of:
                raise WorkflowError('此日期还没有这条记录', 404)
            return self._public(row)

    def list(self, day):
        with self.store() as store:
            rows = store.execute('''SELECT n.*,i.note,i.observed_at,s.summary_json
              FROM v0_nursing n
              JOIN intakes i USING(observation_id)
              LEFT JOIN v0_nursing_summaries s USING(observation_id)
              WHERE n.resident_id=? AND substr(i.observed_at,1,10)=?
              ORDER BY i.observed_at DESC,n.created_at DESC''', (RESIDENT_ID, day)).fetchall()
            return {'items': [self._public(dict(r)) for r in rows], 'model': self.model_info(), 'latest_day': latest_day()}

    def create(self, payload):
        req_resident_id = payload.get('resident_id')
        if req_resident_id not in (None, '') and req_resident_id != RESIDENT_ID:
            raise WorkflowError('请选择统一档案中的王桂芳', 422)
        note = payload.get('note')
        actor = payload.get('caregiver_label')
        key = payload.get('idempotency_key')
        if not isinstance(note, str) or not 1 <= len(note.strip()) <= 5000:
            raise WorkflowError('请输入1–5000字的护理观察', 422)
        if not isinstance(actor, str) or not 1 <= len(actor.strip()) <= 40:
            raise WorkflowError('请填写记录人称呼（最多40字）', 422)
        try:
            uuid.UUID(key)
            observed = datetime.fromisoformat(payload['observed_at'])
            if observed.tzinfo is None:
                raise ValueError()
            observed = observed.astimezone(SHANGHAI)
            if observed.date().isoformat() < '2026-06-01' or observed > datetime.now(SHANGHAI) + timedelta(minutes=1):
                raise ValueError()
        except (KeyError, TypeError, ValueError, AttributeError):
            raise WorkflowError('请填写有效的发生时间，不能晚于当前时间', 422)
        observed_at = observed.isoformat(timespec='seconds')
        request_hash = hashlib.sha256(json.dumps([RESIDENT_ID, note.strip(), actor.strip(), observed_at], ensure_ascii=False).encode()).hexdigest()
        with self.store() as store:
            store.execute('BEGIN IMMEDIATE')
            old = store.execute('SELECT observation_id,request_hash FROM v0_nursing WHERE idempotency_key=?', (key,)).fetchone()
            if old:
                if old['request_hash'] != request_hash:
                    raise WorkflowError('这次提交已保存；修改内容请作为新记录提交', 409)
                return self._public(self._row(store, old['observation_id']))
            observation_id = str(uuid.uuid4())
            caregiver_id = str(uuid.uuid5(uuid.NAMESPACE_URL, 'carebridge:v0:operator:' + actor.strip()))
            store.upsert_intake({'observation_id': observation_id, 'observed_at': observed_at, 'caregiver_id': caregiver_id, 'note': note.strip(), 'synthetic': True, 'interactive': True}, resolve_status='resolved')
            profiles = store.load_residents()
            resolved_mentions, _ = resolve_mentions_local({'observation_id': observation_id, 'note': note.strip()}, profiles)
            if resolved_mentions:
                mention_rows = [
                    {
                        'resident_id': m.get('resident_id') or RESIDENT_ID,
                        'display_name': m.get('display_name') or '王桂芳',
                        'note_slice': m.get('note_slice') or note.strip(),
                        'confidence': float(m.get('confidence', 1.0)),
                    }
                    for m in resolved_mentions
                ]
            else:
                default_person = self._resident_profile(store)
                mention_rows = [{
                    'resident_id': default_person.get('resident_id', RESIDENT_ID),
                    'display_name': default_person.get('full_name') or default_person.get('form_of_address') or '王桂芳',
                    'note_slice': note.strip(),
                    'confidence': 1.0 if req_resident_id else 0.7,
                }]
            store.replace_mentions(observation_id, mention_rows)
            stamp = now()
            store.execute('''INSERT INTO v0_nursing(observation_id,resident_id,idempotency_key,request_hash,caregiver_label,stage,revision,created_at,updated_at)
              VALUES(?,?,?,?,?,'saved',1,?,?)''', (observation_id, RESIDENT_ID, key, request_hash, actor.strip(), stamp, stamp))
            store.commit()
            return self._public(self._row(store, observation_id))

    def start_extract(self, observation_id, revision):
        with self.store() as store:
            store.execute('BEGIN IMMEDIATE')
            row = self._row(store, observation_id)
            if row['stage'] == 'extracting':
                return self._public(row)
            self._editable(row, revision)
            # Existing reviewed edits must never be replaced by retrying AI.
            if row['draft_origin'] in {'manual', 'llm_edited'}:
                raise WorkflowError('已有人工作出的整理，请继续编辑或确认', 409)
            next_revision = revision + 1
            store.execute("UPDATE v0_nursing SET stage='extracting',revision=?,error_code=NULL,updated_at=? WHERE observation_id=?", (next_revision, now(), observation_id))
            store.commit()
            result = self._public(self._row(store, observation_id))
        self.pool.submit(self._run_extract, observation_id, next_revision)
        return result

    def _run_extract(self, observation_id, revision):
        try:
            row = self.get(observation_id)
            observation = {'observation_id': observation_id, 'resident_id': RESIDENT_ID, 'observed_at': row['observed_at'], 'note': row['note'], 'source_kind': 'caregiver_text'}
            events = self._extractor().extract(observation)
            events = self.validate(events, observation)
            if not events:
                raise WorkflowError('no_evidence')
            error = None
        except Exception as failure:
            # Do not put raw provider errors, credentials, or remote content in UI/logs.
            events = []
            error = 'not_configured' if not self.model_info()['configured'] else 'no_evidence' if isinstance(failure, WorkflowError) else 'model_failed'
        summary_draft = None
        try:
            with self.store() as store:
                raw_row = self._row(store, observation_id)
                resident = self._resident_profile(store)
            summary_draft = self._generate_summary_draft(raw_row, events, resident)
        except Exception:
            summary_draft = None
        with self.store() as store:
            store.execute('BEGIN IMMEDIATE')
            row = self._row(store, observation_id)
            if row['revision'] != revision or row['stage'] != 'extracting':
                return
            stamp, encoded = now(), json.dumps(events, ensure_ascii=False)
            model = self.model_info()['model']
            if not error:
                store.execute('INSERT INTO v0_nursing_revisions VALUES(?,?,?,?,?,?)', (observation_id, revision + 1, encoded, 'llm', model, stamp))
            if summary_draft is not None:
                store.execute(
                    'INSERT OR REPLACE INTO v0_nursing_summaries(observation_id,summary_json,updated_at) VALUES(?,?,?)',
                    (observation_id, json.dumps(summary_draft, ensure_ascii=False), stamp),
                )
            store.execute('''UPDATE v0_nursing SET stage=?,revision=?,draft_json=?,draft_origin=?,model=?,error_code=?,updated_at=? WHERE observation_id=?''',
                          ('extraction_failed' if error else 'draft_ready', revision + 1, encoded, None if error else 'llm', model, error, stamp, observation_id))
            store.commit()

    @staticmethod
    def _editable(row, revision):
        if type(revision) is not int or row['revision'] != revision:
            raise WorkflowError('记录已更新，请重新打开后操作', 409)
        if row['stage'] == 'confirmed':
            raise WorkflowError('这条记录已确认，原文和确认版本已锁定', 409)
        if row['stage'] == 'extracting':
            raise WorkflowError('正在整理，请稍候再编辑', 409)

    @staticmethod
    def validate(events, observation):
        if not isinstance(events, list) or len(events) > 8:
            raise WorkflowError('每条记录最多整理8个要点', 422)
        output, seen = [], set()
        for item in events:
            if not isinstance(item, dict):
                raise WorkflowError('整理要点格式不正确', 422)
            for field in ('predicate', 'value', 'source_excerpt'):
                if not isinstance(item.get(field), str) or not 1 <= len(item[field].strip()) <= (5000 if field == 'source_excerpt' else 500):
                    raise WorkflowError('每个要点需填写主题、内容和原文证据', 422)
            if item.get('category') not in EVENT_CATEGORIES:
                raise WorkflowError('请选择有效的要点类型', 422)
            candidate = {k: item[k].strip() for k in ('category', 'predicate', 'value', 'source_excerpt')}
            candidate.update(occurred_at=observation['observed_at'], source_observation_id=observation['observation_id'])
            for field in ('importance', 'confidence'):
                value = item.get(field, .5)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
                    raise WorkflowError('草稿评分格式不正确', 422)
                candidate[field] = value
            event = DeepSeekEventExtractor._validate(candidate, observation, len(output) + 1, observation['observed_at'][:10].replace('-', ''))
            if event is None:
                raise WorkflowError('证据必须是原文中的连续片段；要点只保留可观察内容', 422)
            key = tuple(event[k] for k in ('category', 'predicate', 'value', 'source_excerpt'))
            if key in seen:
                raise WorkflowError('请删除重复的整理要点', 422)
            seen.add(key)
            output.append(event)
        return output

    def save_draft(self, observation_id, revision, events):
        with self.store() as store:
            store.execute('BEGIN IMMEDIATE')
            row = self._row(store, observation_id)
            self._editable(row, revision)
            checked = self.validate(events, row)
            encoded, stamp = json.dumps(checked, ensure_ascii=False), now()
            origin = 'llm_edited' if row['draft_origin'] in {'llm', 'llm_edited'} else 'manual'
            store.execute('INSERT INTO v0_nursing_revisions VALUES(?,?,?,?,?,?)', (observation_id, revision + 1, encoded, origin, row['model'], stamp))
            store.execute("UPDATE v0_nursing SET stage='draft_ready',revision=?,draft_json=?,draft_origin=?,error_code=NULL,updated_at=? WHERE observation_id=?", (revision + 1, encoded, origin, stamp, observation_id))
            store.commit()
            return self._public(self._row(store, observation_id))

    def save_summary(self, observation_id, revision, summary):
        if not isinstance(summary, dict):
            raise WorkflowError('摘要格式无效', 422)
        with self.store() as store:
            store.execute('BEGIN IMMEDIATE')
            row = self._row(store, observation_id)
            self._editable(row, revision)
            base = json.loads(row['summary_json']) if row.get('summary_json') else self.build_summary_draft(row)
            out = dict(base)
            if isinstance(summary.get('status_text'), str) and summary['status_text'].strip():
                out['status_text'] = summary['status_text'].strip()[:300]
            for key, limit in (('key_changes', 5), ('completed', 6), ('pending', 5), ('tips', 3)):
                if key in summary:
                    val = summary[key]
                    if not isinstance(val, list):
                        raise WorkflowError('摘要列表格式无效', 422)
                    out[key] = [str(x).strip()[:200] for x in val if isinstance(x, str) and x.strip()][:limit]
            stamp = now()
            store.execute(
                'INSERT OR REPLACE INTO v0_nursing_summaries(observation_id,summary_json,updated_at) VALUES(?,?,?)',
                (observation_id, json.dumps(out, ensure_ascii=False), stamp),
            )
            store.execute('UPDATE v0_nursing SET updated_at=? WHERE observation_id=?', (stamp, observation_id))
            store.commit()
            return self._public(self._row(store, observation_id))

    def publish(self, observation_id, revision, summary=None):
        with self.store() as store:
            row = self._row(store, observation_id)
            if row['stage'] == 'confirmed':
                return self._public(row)
            self._editable(row, revision)
            events = json.loads(row['draft_json'])
        if summary is not None:
            self.save_summary(observation_id, revision, summary)
        if not events or row['stage'] != 'draft_ready':
            excerpt = row['note'].strip()[:200]
            fallback_event = [{
                'category': 'care_delivery',
                'predicate': '护工交班记录',
                'value': excerpt[:120],
                'source_excerpt': excerpt,
            }]
            updated = self.save_draft(observation_id, revision, fallback_event)
            revision = updated['revision']
        return self.confirm(observation_id, revision)

    def confirm(self, observation_id, revision):
        observed_day = None
        with self.store() as store:
            store.execute('BEGIN IMMEDIATE')
            row = self._row(store, observation_id)
            if row['stage'] == 'confirmed' and row['confirmed_revision'] == revision:
                return self._public(row)
            self._editable(row, revision)
            events = self.validate(json.loads(row['draft_json']), row)
            if row['stage'] != 'draft_ready' or not events:
                raise WorkflowError('请先完成至少一个整理要点再确认', 422)
            event_ids = []
            for index, event in enumerate(events):
                event['memory_id'] = str(uuid.uuid5(uuid.NAMESPACE_URL, f'carebridge:{observation_id}:{revision}:{index}'))
                event['status'] = 'human_confirmed'
                store.upsert_event(event)
                event_ids.append(event['memory_id'])
            observed_day = row['observed_at'][:10]
            day_events = [e for e in store.load_events() if e['resident_id'] == RESIDENT_ID and e['occurred_at'][:10] == observed_day]
            states = build_daily_states([], [], day_events)
            for state in states:
                store.upsert_daily_state(state)
            stamp = now()
            ack = {'event_ids': event_ids, 'daily_state_ids': [s['state_id'] for s in states], 'revision': revision, 'confirmed_by': row['caregiver_label'], 'confirmed_at': stamp, 'source_ref': 'carememory:intake:' + observation_id}
            store.execute("UPDATE v0_nursing SET stage='confirmed',revision=?,confirmed_revision=?,confirmed_at=?,confirmation_json=?,updated_at=? WHERE observation_id=?", (revision + 1, revision, stamp, json.dumps(ack, ensure_ascii=False), stamp, observation_id))
            store.commit()
            result = self._public(self._row(store, observation_id))
        if observed_day and self._chat_client() is not None:
            self.pool.submit(self._run_consolidation_safe, observed_day)
        return result

    def _run_consolidation_safe(self, as_of):
        try:
            self.consolidate_now(as_of)
        except Exception:
            self._consolidation_state = 'failed'

    def consolidate_now(self, as_of, client=None):
        active_client = client or self._chat_client()
        if active_client is None:
            return {'ran': False, 'reason': 'not_configured'}
        self._consolidation_state = 'running'
        with self.store() as store:
            profiles = store.load_residents(as_of=as_of)
            observations = store.load_intakes()
            pipeline = LLMPipeline(active_client, store=store)
            pipeline.process_new_events(
                profiles=profiles,
                observations=observations,
                run_dir=self.pipeline_dir,
            )
            pipeline.reflect_for_day(
                as_of=as_of,
                profiles=profiles,
                observations=observations,
                run_dir=self.pipeline_dir,
                resident_ids=[RESIDENT_ID],
            )
            store.commit()
            counts = {
                'facts': store.count('facts'),
                'trends': store.count('trends'),
                'follow_ups': store.count('follow_ups'),
            }
        self._consolidation_state = 'completed'
        return {'ran': True, 'as_of': as_of, 'counts': counts}

    def preview_mentions(self, note):
        text = str(note or '').strip()
        if not text:
            return {'mentions': [], 'unresolved': []}
        with self.store() as store:
            profiles = store.load_residents()
        mentions, misses = resolve_mentions_local({'observation_id': 'preview', 'note': text}, profiles)
        return {'mentions': mentions, 'unresolved': misses}

    def insights(self, as_of):
        with self.store() as store:
            resident = self._resident_profile(store)
            display_name = resident.get('form_of_address') or resident.get('full_name') or '长者'
            all_facts = [f for f in store.load_facts() if f.get('resident_id') == RESIDENT_ID and str(f.get('valid_from') or '') <= as_of]
            clusters_by_id = {c['cluster_id']: c for c in store.load_fact_clusters() if c.get('resident_id') == RESIDENT_ID}
            pending = []
            for f in filter_pending_facts(all_facts):
                cluster = clusters_by_id.get(f.get('cluster_id') or '')
                pending.append({
                    'memory_id': f['memory_id'],
                    'resident_id': f['resident_id'],
                    'display_name': display_name,
                    'predicate': f['predicate'],
                    'value': f['value'],
                    'status': f['status'],
                    'status_zh': FACT_STATUS_ZH.get(f['status'], f['status']),
                    'relation': f.get('relation'),
                    'supersedes': f.get('supersedes'),
                    'valid_from': f.get('valid_from'),
                    'confidence': f.get('confidence'),
                    'cluster_span': f"{cluster.get('first_date')} ~ {cluster.get('last_date')}（{cluster.get('support_count')} 条）" if cluster else None,
                })
            confirmed = [
                {
                    'memory_id': f['memory_id'],
                    'predicate': f['predicate'],
                    'value': f['value'],
                    'fact_type': f.get('fact_type'),
                    'valid_from': f.get('valid_from'),
                    'support_count': f.get('support_count'),
                }
                for f in all_facts if f.get('status') == 'confirmed'
            ]
            trends = [
                {
                    'memory_id': t['memory_id'],
                    'dimension': t['dimension'],
                    'dimension_zh': DIMENSION_ZH.get(t['dimension'], t['dimension']),
                    'direction': t.get('direction'),
                    'window_start': t.get('window_start'),
                    'window_end': t.get('window_end'),
                    'detected_on': t.get('detected_on'),
                    'severity': t.get('severity'),
                    'status': t.get('status'),
                    'content': t.get('content'),
                }
                for t in store.load_trends()
                if t.get('resident_id') == RESIDENT_ID and str(t.get('detected_on') or '') <= as_of
            ]
            follow_ups = [
                {
                    'follow_up_id': fu['follow_up_id'],
                    'title': fu['title'],
                    'priority': fu.get('priority'),
                    'question_to_confirm': fu.get('question_to_confirm'),
                    'suggested_action': fu.get('suggested_action'),
                    'due_date': fu.get('due_date'),
                    'status': fu.get('status'),
                }
                for fu in store.load_follow_ups()
                if fu.get('resident_id') == RESIDENT_ID and str(fu.get('created_at') or '')[:10] <= as_of
            ]
            status = 'completed' if (all_facts or trends or follow_ups) else ('ready' if self.model_info()['configured'] else 'not_configured')
            return {
                'resident_id': RESIDENT_ID,
                'as_of': as_of,
                'pending_facts': pending,
                'confirmed_facts': confirmed,
                'trends': trends,
                'follow_ups': follow_ups,
                'consolidation_status': status if self._consolidation_state == 'idle' else self._consolidation_state,
            }

    def review_fact(self, memory_id, action):
        action = str(action or '').strip().lower()
        if action not in {'confirm', 'reject', 'supersede'}:
            raise WorkflowError('不支持的事实审核操作', 422)
        with self.store() as store:
            facts = store.load_facts()
            clusters = store.load_fact_clusters()
            target = find_by(facts, 'memory_id', memory_id)
            if target is None:
                raise WorkflowError('未找到待确认的长期事实', 404)
            if action == 'confirm':
                ok, message = apply_confirm(facts, clusters, memory_id)
            elif action == 'reject':
                ok, message = apply_reject(facts, clusters, memory_id)
            else:
                old_id = target.get('supersedes')
                if not old_id:
                    raise WorkflowError('该候选事实没有可取代的旧事实', 422)
                ok, message = apply_supersede_rows(facts, clusters, old_id, memory_id)
            if not ok:
                raise WorkflowError(message, 400)
            for f in facts:
                store.upsert_fact(f)
            for c in clusters:
                store.upsert_fact_cluster(c)
            store.commit()
            return {'ok': True, 'memory_id': memory_id, 'action': action, 'status': target.get('status'), 'message': message}

    def history(self, as_of, filter_key='all', author='', static_records=None, capture_service=None):
        items = []
        with self.store() as store:
            resident = self._resident_profile(store)
            display_name = resident.get('form_of_address') or resident.get('full_name') or '长者'
            confirmed_rows = store.execute('''SELECT n.*,i.note,i.observed_at,i.synthetic,i.interactive,s.summary_json
              FROM v0_nursing n
              JOIN intakes i USING(observation_id)
              LEFT JOIN v0_nursing_summaries s USING(observation_id)
              WHERE n.resident_id=? AND n.stage='confirmed' AND substr(i.observed_at,1,10)<=?
              ORDER BY i.observed_at DESC, n.confirmed_at DESC''', (RESIDENT_ID, as_of)).fetchall()
            seen_obs_ids = set()
            for r in confirmed_rows:
                row = self._public(dict(r))
                if capture_service is not None:
                    row = capture_service.summary(row)
                seen_obs_ids.add(row['observation_id'])
                summary = row.get('summary_draft') or self.build_summary_draft(row, events=row['events'], resident=resident)
                bullets = summary.get('completed') or [f"{e['predicate']}：{e['value']}" for e in row['events'][:4]]
                items.append({
                    'id': row['observation_id'],
                    'source_type': 'interactive',
                    'observed_at': row['observed_at'],
                    'time_label': row['observed_at'][:16].replace('T', ' '),
                    'author': row['caregiver_label'],
                    'resident_name': display_name,
                    'status': '已发布',
                    'title': f"{display_name} · 护理交班记录",
                    'status_text': summary.get('status_text', ''),
                    'bullets': bullets[:4],
                    'note': row['note'],
                    'summary_draft': summary,
                    'events': row['events'],
                    'capture_summary': row.get('capture_summary'),
                })
            intake_rows = store.execute('''SELECT i.* FROM intakes i
              LEFT JOIN v0_nursing n USING(observation_id)
              WHERE n.observation_id IS NULL AND substr(i.observed_at,1,10)<=?
              ORDER BY i.observed_at DESC''', (as_of,)).fetchall()
            for r in intake_rows:
                rec = dict(r)
                if rec['observation_id'] in seen_obs_ids:
                    continue
                note = (rec.get('note') or '').strip()
                items.append({
                    'id': rec['observation_id'],
                    'source_type': 'carememory_intake',
                    'observed_at': rec['observed_at'],
                    'time_label': str(rec['observed_at'])[:16].replace('T', ' '),
                    'author': '值班护工',
                    'resident_name': display_name,
                    'status': '已归档',
                    'title': f"{display_name} · 历史护理观察",
                    'status_text': note[:80] + ('…' if len(note) > 80 else ''),
                    'bullets': [line.strip() for line in note.splitlines() if line.strip()][:3] or [note[:100]],
                    'note': note,
                    'summary_draft': None,
                    'events': [],
                    'capture_summary': None,
                })
        for pair in (static_records or []):
            raw = pair.get('raw') or {}
            draft = pair.get('draft') or {}
            if draft.get('review_status') == 'pending_review':
                continue
            captured_at = raw.get('captured_at') or ''
            if not captured_at or captured_at[:10] > as_of:
                continue
            modality_zh = {'voice_transcript': '语音转写', 'paper_form_photo_description': '表单照片', 'text': '文字记录', 'free_text': '文字记录'}.get(raw.get('modality'), '历史记录')
            content = (raw.get('content') or '').strip()
            items.append({
                'id': 'archive:' + str(raw.get('input_id', '')),
                'source_type': 'archive_multimodal',
                'observed_at': captured_at,
                'time_label': captured_at[:16].replace('T', ' '),
                'author': raw.get('captured_by') or '值班护工',
                'resident_name': display_name,
                'status': '已归档',
                'title': f"{display_name} · {modality_zh}",
                'status_text': content[:80] + ('…' if len(content) > 80 else ''),
                'bullets': [content[:100]] if content else [],
                'note': content,
                'summary_draft': None,
                'structured_record': draft.get('structured_record'),
                'events': [],
                'capture_summary': None,
            })
        items.sort(key=lambda x: x.get('observed_at') or '', reverse=True)
        if filter_key == 'today':
            items = [x for x in items if str(x.get('observed_at') or '')[:10] == as_of]
        elif filter_key == 'mine' and author.strip():
            items = [x for x in items if x.get('author') == author.strip()]
        return {'as_of': as_of, 'filter': filter_key, 'items': items, 'total': len(items)}

    def memory(self, as_of, day_only=False):
        with self.store() as store:
            items = []
            for event in store.load_events():
                if event['resident_id'] != RESIDENT_ID or event['occurred_at'][:10] > as_of:
                    continue
                if day_only and event['occurred_at'][:10] != as_of:
                    continue
                sources = []
                for obs_id in event['source_observation_ids']:
                    linked = store.execute('SELECT 1 FROM v0_nursing WHERE observation_id=?',(obs_id,)).fetchone()
                    if not linked:
                        exists = store.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v0_activity_memory'").fetchone()
                        imported = store.execute('SELECT a.*,i.note FROM v0_activity_memory a JOIN intakes i USING(observation_id) WHERE observation_id=?',(obs_id,)).fetchone() if exists else None
                        if imported:
                            sources.append({'observation_id':obs_id,'source_ref':imported['source_ref'],'note':imported['note'],
                                            'observed_at':imported['occurred_at'],'caregiver_label':imported['actor'],
                                            'confirmed_at':imported['confirmed_at'],'draft_origin':'plantcog','module':'plantcog',
                                            'activity_id':imported['activity_id']})
                        continue
                    row = self._row(store, obs_id)
                    if row['stage'] != 'confirmed':
                        continue
                    source={k: self._public(row)[k] for k in ('observation_id', 'source_ref', 'note', 'observed_at', 'caregiver_label', 'confirmed_at', 'draft_origin')}
                    exists=store.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v0_rhythm_trials'").fetchone()
                    training=store.execute('SELECT trial_id FROM v0_rhythm_trials WHERE observation_id=?',(obs_id,)).fetchone() if exists else None
                    if training:source.update(module='rhythm_hand_heal',draft_origin='rhythm_hand_heal',source_ref='rhythm:trial:'+training[0])
                    captures=store.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v0_captures'").fetchone()
                    capture=store.execute('SELECT capture_id FROM v0_captures WHERE observation_id=?',(obs_id,)).fetchone() if captures else None
                    if capture:source['capture_id']=capture[0]
                    sources.append(source)
                items.append({**event, 'sources': sources})
            states = [s for s in store.load_daily_states() if s['resident_id'] == RESIDENT_ID and s['date'] <= as_of]
        insight_data = self.insights(as_of)
        return {
            'resident_id': RESIDENT_ID,
            'as_of': as_of,
            'events': items if day_only else items[-100:],
            'daily_states': states,
            'event_count': len(items),
            'daily_state_count': len(states),
            'facts': insight_data['confirmed_facts'],
            'pending_facts': insight_data['pending_facts'],
            'trends': insight_data['trends'],
            'follow_ups': insight_data['follow_ups'],
            'long_term_consolidation': insight_data['consolidation_status'],
        }
