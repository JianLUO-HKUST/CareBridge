"""Pinned camera trainer -> immutable result -> existing nursing review workflow."""
import hashlib
import json
import math
import threading
import uuid
from datetime import datetime
import manage
import paths

from nursing import RESIDENT_ID, SHANGHAI, WorkflowError, now, latest_day

PHASES = {'sync':'同步训练','async-basic':'初级异步','async-advanced':'高级异步'}


class RhythmService:
    def __init__(self, nursing):
        self.nursing = nursing
        self.lock = threading.RLock()
        with nursing.store() as store:
            store.conn.executescript('''
CREATE TABLE IF NOT EXISTS v0_rhythm_runs (
 run_id TEXT PRIMARY KEY, resident_id TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v0_rhythm_trials (
 trial_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES v0_rhythm_runs(run_id),
 content_hash TEXT NOT NULL, raw_json TEXT NOT NULL, observation_id TEXT,
 occurred_at TEXT NOT NULL, received_at TEXT NOT NULL);
''')
            store.commit()

    def get(self, run_id):
        with self.nursing.store() as store:
            row = store.execute('SELECT * FROM v0_rhythm_runs WHERE run_id=?',(run_id,)).fetchone()
        if not row: raise WorkflowError('未找到本次训练入口',404)
        ds_meta = paths.dataset_config()
        history = manage.read_json(paths.dataset_source_dir() / '06_rhythm_hand_heal/rhythm_hand_heal_sessions.json')
        seed = history[-1]
        settings = {k: seed['input'][k] for k in ('cognitive_level', 'motor_ability', 'difficulty_level', 'target_duration')}
        return {
            **dict(row),
            'participant_id': ds_meta.get('rhythm_participant_id', 'CB-1001'),
            'display_name': ds_meta.get('display_name', '王奶奶'),
            'settings_seed': settings,
            'settings_source_date': seed['started_at'][:10],
        }

    def launch(self, payload):
        actor = payload.get('actor')
        if not isinstance(actor,str) or not 1<=len(actor.strip())<=40: raise WorkflowError('请填写护工称呼',422)
        try: run_id = str(uuid.UUID(payload.get('request_key')))
        except (ValueError,TypeError,AttributeError): raise WorkflowError('训练提交标识无效',422)
        with self.lock,self.nursing.store() as store:
            old = store.execute('SELECT actor FROM v0_rhythm_runs WHERE run_id=?',(run_id,)).fetchone()
            if old and old[0]!=actor.strip(): raise WorkflowError('该提交标识已用于其他请求',409)
            store.execute('INSERT OR IGNORE INTO v0_rhythm_runs VALUES(?,?,?,?)',(run_id,RESIDENT_ID,actor.strip(),now()))
            store.commit()
        return self.get(run_id)

    def list(self, day):
        with self.nursing.store() as store:
            rows = [dict(r) for r in store.execute('SELECT t.*,r.actor,n.stage,n.revision FROM v0_rhythm_trials t JOIN v0_rhythm_runs r USING(run_id) LEFT JOIN v0_nursing n USING(observation_id) WHERE substr(t.occurred_at,1,10)<=? ORDER BY occurred_at DESC',(day,))]
        for row in rows:
            row['trial'] = json.loads(row.pop('raw_json'))
        return {'items':rows,'today':latest_day()}

    @staticmethod
    def validate(trial, run):
        if not isinstance(trial,dict): raise WorkflowError('训练结果格式无效',422)
        if trial.get('participant_id')!='CB-1001' or trial.get('carebridge_session_id')!=run['run_id']:
            raise WorkflowError('训练结果老人或入口身份不匹配，未导入',409)
        if trial.get('phase_code') not in PHASES: raise WorkflowError('训练模式无效',422)
        if not isinstance(trial.get('trial_id'),str) or not 1<=len(trial['trial_id'])<=120: raise WorkflowError('训练结果标识无效',422)
        try:
            start = datetime.fromisoformat(trial['started_at'].replace('Z','+00:00'))
            end = datetime.fromisoformat(trial['ended_at'].replace('Z','+00:00'))
            created = datetime.fromisoformat(run['created_at'])
            if not start.tzinfo or not end.tzinfo or start < created or end < start or end > datetime.now(SHANGHAI): raise ValueError()
        except (ValueError,TypeError,KeyError,AttributeError): raise WorkflowError('训练时间无效或早于本次入口',422)
        def number(key,lo,hi,nullable=False,integer=False):
            value=trial.get(key)
            if value is None and nullable:return None
            if type(value) not in {int,float} or not math.isfinite(value) or not lo<=value<=hi or (integer and type(value) is not int):
                raise WorkflowError('训练指标无效：'+key,422)
            return value
        duration=number('duration_ms',1,3600000)
        if duration>(end-start).total_seconds()*1000+2000:raise WorkflowError('训练计时超过起止时间',422)
        for side in ('left','right'):
            hits=number(side+'_hits',0,100000,integer=True);total=number(side+'_total',0,100000,integer=True)
            if hits>total: raise WorkflowError('命中次数超过完成轮数',422)
            rate=number(side+'_accuracy',0,100)
            expected=math.floor(hits/total*100+.5) if total else 0
            if rate!=expected:raise WorkflowError('准确率与轮数不一致',422)
        rate=number('overall_accuracy',0,100)
        total=trial['left_total']+trial['right_total'];hits=trial['left_hits']+trial['right_hits']
        if rate!=(math.floor(hits/total*100+.5) if total else 0):raise WorkflowError('整体准确率与轮数不一致',422)
        number('async_accuracy',0,100,True);number('avg_timing_bias_ms',0,3600000,True)
        if trial.get('end_reason') not in {'completed','stopped','music_ended'}:raise WorkflowError('未知训练结束原因',422)
        return start.astimezone(SHANGHAI).isoformat(timespec='seconds')

    def submit(self, run_id, trial):
        with self.lock:
            run=self.get(run_id)
            # Same accepted result may be retried after a restart, preserving its original receipt.
            raw=json.dumps(trial,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
            stamp=hashlib.sha256(raw.encode()).hexdigest()
            occurred=self.validate(trial,run)
            with self.nursing.store() as store:
                old=store.execute('SELECT * FROM v0_rhythm_trials WHERE trial_id=?',(trial['trial_id'],)).fetchone()
                if old and (old['content_hash']!=stamp or old['run_id']!=run_id):raise WorkflowError('同一训练结果出现不同内容，停止覆盖',409)
                store.execute('INSERT OR IGNORE INTO v0_rhythm_trials VALUES(?,?,?,?,NULL,?,?)',(trial['trial_id'],run_id,stamp,raw,occurred,now()));store.commit()
            mode=PHASES[trial['phase_code']]
            summary=f"{mode}；实际训练{trial['duration_ms']/1000:g}秒；左手{trial['left_accuracy']}%（{trial['left_hits']}/{trial['left_total']}），右手{trial['right_accuracy']}%（{trial['right_hits']}/{trial['right_total']}），整体{trial['overall_accuracy']}%；结束原因{trial['end_reason']}。"
            if trial.get('avg_timing_bias_ms') is not None:summary+=f"命中相对本轮首拍的平均绝对延迟{trial['avg_timing_bias_ms']}ms。"
            summary+='这是单次训练表现。'
            note='【节奏手愈模块自动回传 · 合成画像演示】'+summary
            row=self.nursing.create({'resident_id':RESIDENT_ID,'observed_at':occurred,'note':note,'caregiver_label':run['actor'],'idempotency_key':str(uuid.uuid5(uuid.NAMESPACE_URL,run_id+':'+trial['trial_id'])),'generate_draft':False})
            with self.nursing.store() as store:
                store.execute('UPDATE v0_rhythm_trials SET observation_id=? WHERE trial_id=?',(row['observation_id'],trial['trial_id']));store.commit()
            if row['stage']=='saved':row=self.nursing.save_draft(row['observation_id'],row['revision'],[{'category':'activity','predicate':'本次节奏训练表现','value':summary,'source_excerpt':summary}])
            return {'trial_id':trial['trial_id'],'observation_id':row['observation_id'],'stage':row['stage'],'formal_memory_written':row['stage']=='confirmed'}
