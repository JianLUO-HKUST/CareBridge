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

SHANGHAI = timezone(timedelta(hours=8))
RESIDENT_ID = '9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21'
ROOT = Path(__file__).resolve().parent
# Import the audited implementation, without creating a second business DB.
SOURCE = manage.workspace_path(manage.read_json(ROOT / 'config/repositories.lock.json')['repositories']['carememory']['path'])
sys.path.insert(0, str(SOURCE / 'src'))
from carememory.deepseek import DeepSeekChatClient, DeepSeekConfig
from carememory.llm_extractor import DeepSeekEventExtractor, EVENT_CATEGORIES
from carememory.pipeline import build_daily_states
from carememory.store import MemoryStore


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
'''


class NursingService:
    def __init__(self, db=None, extractor=None):
        self.db = Path(db or ROOT / 'runtime/carememory.sqlite').resolve()
        if not self.db.is_relative_to((ROOT / 'runtime').resolve()):
            raise WorkflowError('护理数据库必须位于独立运行目录')
        marker = self.db.parent / 'ownership.json'
        if not self.db.is_file() or not marker.is_file() or manage.read_json(marker).get('resident_id') != RESIDENT_ID:
            raise WorkflowError('请先准备V0独立数据库')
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
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='carebridge-extract')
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

    def model_info(self):
        config = manage.read_json(ROOT / 'config/nursing-model.json')
        return {'configured': bool(self.extractor or os.environ.get(config['api_key_environment'])),
                'provider': config['provider'], 'model': config['model']}

    def _extractor(self):
        if self.extractor:
            return self.extractor
        config = manage.read_json(ROOT / 'config/nursing-model.json')
        key = os.environ.get(config['api_key_environment'], '').strip()
        if not key:
            raise WorkflowError('尚未配置模型', 503)
        return DeepSeekEventExtractor(DeepSeekChatClient(DeepSeekConfig(
            api_key=key, base_url=config['base_url'], model=config['model'],
            timeout_seconds=config['timeout_seconds'], max_tokens=1200)))

    @staticmethod
    def _row(store, observation_id):
        row = store.execute('''SELECT n.*,i.note,i.observed_at,i.synthetic,i.interactive
          FROM v0_nursing n JOIN intakes i USING(observation_id) WHERE observation_id=?''', (observation_id,)).fetchone()
        if not row:
            raise WorkflowError('未找到这条护理记录', 404)
        return dict(row)

    @staticmethod
    def _public(row):
        result = {key: row[key] for key in ('observation_id', 'resident_id', 'caregiver_label', 'stage', 'revision', 'draft_origin', 'model', 'created_at', 'updated_at', 'confirmed_at', 'observed_at', 'note')}
        result['events'] = json.loads(row['draft_json'])
        result['confirmation'] = json.loads(row['confirmation_json']) if row['confirmation_json'] else None
        result['source_ref'] = 'carememory:intake:' + row['observation_id']
        result['synthetic'] = True
        result['error'] = {
            'not_configured': '原文已保存，模型尚未配置。可稍后重试或人工整理。',
            'model_failed': '原文已保存，本次AI整理未完成。可重试或人工整理。',
            'no_evidence': '原文已保存，未获得通过证据校验的草稿。请补充描述或人工整理。',
            'interrupted': '上次整理被中断，原文已保存。请重试或人工整理。'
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
            rows = store.execute('''SELECT n.*,i.note,i.observed_at FROM v0_nursing n
              JOIN intakes i USING(observation_id) WHERE n.resident_id=? AND substr(i.observed_at,1,10)=?
              ORDER BY i.observed_at DESC,n.created_at DESC''', (RESIDENT_ID, day)).fetchall()
            return {'items': [self._public(dict(r)) for r in rows], 'model': self.model_info(), 'latest_day': latest_day()}

    def create(self, payload):
        if payload.get('resident_id') != RESIDENT_ID:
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
            # Explicit resident selection owns identity; name matching is unnecessary.
            store.replace_mentions(observation_id, [{'resident_id': RESIDENT_ID, 'display_name': '王桂芳', 'note_slice': note.strip(), 'confidence': 1.0}])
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
        with self.store() as store:
            store.execute('BEGIN IMMEDIATE')
            row = self._row(store, observation_id)
            if row['revision'] != revision or row['stage'] != 'extracting':
                return
            stamp, encoded = now(), json.dumps(events, ensure_ascii=False)
            model = self.model_info()['model']
            if not error:
                store.execute('INSERT INTO v0_nursing_revisions VALUES(?,?,?,?,?,?)', (observation_id, revision + 1, encoded, 'llm', model, stamp))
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

    def confirm(self, observation_id, revision):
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
            day_events = [e for e in store.load_events() if e['resident_id'] == RESIDENT_ID and e['occurred_at'][:10] == row['observed_at'][:10]]
            states = build_daily_states([], [], day_events)
            for state in states:
                store.upsert_daily_state(state)
            stamp = now()
            ack = {'event_ids': event_ids, 'daily_state_ids': [s['state_id'] for s in states], 'revision': revision, 'confirmed_by': row['caregiver_label'], 'confirmed_at': stamp, 'source_ref': 'carememory:intake:' + observation_id}
            store.execute("UPDATE v0_nursing SET stage='confirmed',revision=?,confirmed_revision=?,confirmed_at=?,confirmation_json=?,updated_at=? WHERE observation_id=?", (revision + 1, revision, stamp, json.dumps(ack, ensure_ascii=False), stamp, observation_id))
            store.commit()
            return self._public(self._row(store, observation_id))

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
            return {'resident_id': RESIDENT_ID, 'as_of': as_of, 'events': items if day_only else items[-100:], 'daily_states': states,
                    'event_count': len(items), 'daily_state_count': len(states), 'long_term_consolidation': 'not_run'}
