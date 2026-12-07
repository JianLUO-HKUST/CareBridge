"""Audited module adapters: memory -> reviewed plan -> garden -> memory/feedback.

SQLite owns workflow intents and acknowledgments. Module ledgers retain their
business records. All remote mutations have stable keys or read-back checks.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import traceback
import urllib.error
import urllib.request
import uuid
from datetime import datetime

from nursing import NursingService, RESIDENT_ID, SHANGHAI, WorkflowError, build_daily_states, latest_day, now
from carememory.medical_safety import medical_safety_guard

BLOCKS = {'observe':'观察', 'recall':'回忆', 'sense':'感知', 'decide':'决定', 'predict':'预测'}
LEVELS = {2:'独立完成', 1:'引导后完成', 0:'需要较多协助 / 未完成'}
TYPES = {'状态观察', '翻身护理', '身体活动', '认知训练', '情绪陪伴', '饮食关注', '家属互动'}


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def identity(value):
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise WorkflowError('提交标识无效，请重新打开页面', 422)


def text(value, label, limit=2000):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise WorkflowError(f'请填写{label}（最多{limit}字）', 422)
    return value.strip()


SCHEMA = '''
CREATE TABLE IF NOT EXISTS v0_loop_plans (
 plan_id TEXT PRIMARY KEY, resident_id TEXT NOT NULL, plan_date TEXT NOT NULL,
 request_key TEXT UNIQUE NOT NULL, request_hash TEXT NOT NULL,
 stage TEXT NOT NULL, revision INTEGER NOT NULL, source_version TEXT NOT NULL,
 context_json TEXT NOT NULL, tasks_json TEXT NOT NULL DEFAULT '[]', model TEXT,
 ledger_revision INTEGER NOT NULL, delivery_json TEXT, actor TEXT NOT NULL,
 edited INTEGER NOT NULL DEFAULT 0, error TEXT, created_at TEXT NOT NULL, approved_at TEXT
);
CREATE TABLE IF NOT EXISTS v0_loop_activities (
 activity_id TEXT PRIMARY KEY, plan_id TEXT NOT NULL REFERENCES v0_loop_plans(plan_id),
 task_id TEXT NOT NULL, session_id TEXT UNIQUE, stage TEXT NOT NULL,
 revision INTEGER NOT NULL, actor TEXT NOT NULL, responses_json TEXT,
 confirm_json TEXT, sync_state TEXT NOT NULL DEFAULT 'not_confirmed',
 ack_json TEXT, error TEXT, created_at TEXT NOT NULL,
 UNIQUE(plan_id, task_id)
);
CREATE TABLE IF NOT EXISTS v0_activity_memory (
 observation_id TEXT PRIMARY KEY REFERENCES intakes(observation_id), activity_id TEXT UNIQUE NOT NULL,
 source_activity_id TEXT UNIQUE NOT NULL, source_ref TEXT NOT NULL,
 content_hash TEXT NOT NULL, raw_json TEXT NOT NULL, normalized_json TEXT NOT NULL,
 event_ids_json TEXT NOT NULL, actor TEXT NOT NULL, occurred_at TEXT NOT NULL,
 confirmed_at TEXT NOT NULL, imported_at TEXT NOT NULL
);
'''


class CareLoop:
    def __init__(self, nursing, master, health_port, garden_port):
        self.nursing, self.master = nursing, master
        self.urls = {'health':f'http://127.0.0.1:{health_port}', 'garden':f'http://127.0.0.1:{garden_port}'}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.lock = threading.RLock()
        with nursing.store() as store:
            store.conn.executescript(SCHEMA)
            store.execute("UPDATE v0_loop_plans SET stage='failed',error='上次生成被中断，请重新生成',revision=revision+1 WHERE stage='generating'")
            store.commit()

    def rpc(self, module, path, payload=None):
        request = urllib.request.Request(self.urls[module] + path,
                    data=encode(payload).encode() if payload is not None else None,
                    headers={'Content-Type':'application/json'})
        try:
            with self.opener.open(request, timeout=55 if path == '/api/generate-plan' else 8) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            # Module errors are already sanitized; do not forward arbitrary bodies.
            status = error.code
            raise WorkflowError('模块拒绝请求，请核对版本、时长约束或模型配置后重试' if status != 409 else '模块记录已变化，请重新核对；已有记录未覆盖', status if status in {409,422,503} else 502)
        except (OSError, ValueError):
            raise WorkflowError('模块响应未确认，可重试核对；不会自动重复创建业务记录', 503)

    @staticmethod
    def row(store, table, key, value):
        row = store.execute(f'SELECT * FROM {table} WHERE {key}=?', (value,)).fetchone()
        if not row:
            raise WorkflowError('未找到这条计划或活动', 404)
        return dict(row)

    def plan(self, plan_id):
        with self.nursing.store() as store:
            row = self.row(store, 'v0_loop_plans', 'plan_id', plan_id)
        return self.public_plan(row)

    @staticmethod
    def public_plan(row):
        result = {k:row[k] for k in ('plan_id','plan_date','stage','revision','source_version','actor','error','created_at','approved_at','model','edited')}
        result['tasks'] = json.loads(row['tasks_json'])
        context = json.loads(row['context_json'])
        result['evidence'] = context['careMemory']['evidence_events']
        result['session_support'] = context['careMemory']['session_support']
        return result

    def state(self, day):
        with self.nursing.store() as store:
            plans = [self.public_plan(dict(r)) for r in store.execute('SELECT * FROM v0_loop_plans WHERE plan_date=? ORDER BY created_at,plan_id', (day,))]
            activities = []
            for row in store.execute('''SELECT a.*,p.plan_date FROM v0_loop_activities a JOIN v0_loop_plans p USING(plan_id)
                                      WHERE p.plan_date=? ORDER BY a.created_at''', (day,)):
                item = dict(row)
                result = store.execute('SELECT normalized_json FROM v0_activity_memory WHERE activity_id=?', (item['activity_id'],)).fetchone()
                activities.append({k:item[k] for k in ('activity_id','plan_id','task_id','session_id','stage','revision','sync_state','actor','error','created_at')})
                activities[-1]['result'] = json.loads(result[0]) if result else None
        return {'plans':plans,'activities':activities,'today':latest_day(), 'synthetic':True}

    def memory_projection(self, day):
        memory = self.nursing.memory(day)
        evidence = [{'memory_id':e['memory_id'], 'occurred_at':e['occurred_at'], 'category':e['category'],
                     'statement':e['predicate']+'：'+e['value'], 'source_excerpt':e['source_excerpt'],
                     'source_refs':[s['source_ref'] for s in e['sources']]} for e in memory['events']]
        with self.nursing.store() as store:
            # 历史回填的园艺记录 normalized_json 不含 event_ids，用 event_ids_json 列补齐，保证校验可以识别。
            sessions = []
            for r in store.execute('SELECT normalized_json,event_ids_json FROM v0_activity_memory WHERE substr(occurred_at,1,10)<=? ORDER BY occurred_at,activity_id', (day,)):
                session = json.loads(r[0])
                if 'event_ids' not in session:
                    session['event_ids'] = json.loads(r[1]) if r[1] else []
                sessions.append(session)
            exists=store.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v0_rhythm_trials'").fetchone()
            # 历史回填的训练记录只有精简字段（无 phase_code/started_at/ended_at），用 occurred_at 兜底，避免整份计划无法生成。
            training=[{**json.loads(r[0]),'_occurred_at':r[1]} for r in store.execute("SELECT t.raw_json,t.occurred_at FROM v0_rhythm_trials t JOIN v0_nursing n USING(observation_id) WHERE n.stage='confirmed' AND substr(t.occurred_at,1,10)<=? ORDER BY t.occurred_at",(day,))] if exists else []
        # Plan from the caregiver-confirmed interpretation, never silently override
        # an edited observation with the original camera metric snapshot.
        reviewed_training=[]
        for trial in training[-10:]:
            source='rhythm:trial:'+trial['trial_id']
            linked=[e for e in evidence if source in e['source_refs']]
            if linked:
                occurred=trial.get('_occurred_at')
                reviewed_training.append({'trial_id':trial['trial_id'],'phase_code':trial.get('phase_code'),'started_at':trial.get('started_at') or occurred,'ended_at':trial.get('ended_at') or occurred,'source_ref':source,'evidenceIds':[e['memory_id'] for e in linked],'confirmed_observations':[e['statement'] for e in linked]})
        projection = {'evidence_events':evidence, 'session_support':sessions, 'training_results':reviewed_training,
                      'activityTolerance':self.master['usual']['activity'],
                      'cognitiveTraining':'本次园艺支持情况和已确认的节奏训练表现只用于日常任务建议，不是认知诊断；准确率为0–100百分数，时间偏差是相对本轮首拍的平均绝对延迟。',
                      'emotionalPreference':'；'.join(self.master['preferences']),
                      'riskPattern':'当日测量未由本接口提供，禁止编造。',
                      'familyInteraction':self.master['emergency_contact']['usual_contact_pattern']}
        return projection, digest(projection)

    def generate(self, day, payload):
        key, actor = identity(payload.get('request_key')), text(payload.get('actor'), '审核人称呼', 40)
        request_hash = digest([day, actor])
        with self.lock:
            with self.nursing.store() as store:
                old = store.execute('SELECT * FROM v0_loop_plans WHERE request_key=?', (key,)).fetchone()
                if old:
                    if old['request_hash'] != request_hash: raise WorkflowError('提交标识已用于另一请求',409)
                    return self.public_plan(dict(old))
            projection, version = self.memory_projection(day)
            if not projection['evidence_events']:
                raise WorkflowError('请先确认一条护理记录，再生成基于记忆的计划',422)
            ledger = self.rpc('health', '/api/day?mode=live&date='+day)
            resident = {'id':1001,'sourceResidentId':RESIDENT_ID,'name':self.master['display_name'],
                        'age':int(day[:4])-int(self.master['birth_date'][:4])-(day[5:]<self.master['birth_date'][5:]),
                        'room':self.master['room'],'care':self.master['care_level'],'careMemory':projection}
            context = {'resident':resident, 'careMemory':projection, 'planDate':day,
                       'dateContext':{'synthetic':True,'timeZone':'Asia/Shanghai','source':'confirmed_carememory'},
                       'recentTasks':[t for t in ledger['tasks'] if t['residentId']==1001],
                       'recentFeedbacks':[f for f in ledger.get('priorFeedbacks',[])+ledger['feedbacks'] if f['residentId']==1001][-20:]}
            plan_id = str(uuid.uuid4())
            with self.nursing.store() as store:
                store.execute('INSERT INTO v0_loop_plans(plan_id,resident_id,plan_date,request_key,request_hash,stage,revision,source_version,context_json,ledger_revision,actor,created_at) VALUES(?,?,?,?,?,\'generating\',1,?,?,?,?,?)',
                              (plan_id,RESIDENT_ID,day,key,request_hash,version,encode(context),ledger['revision'],actor,now()))
                store.commit()
            self.nursing.pool.submit(self._generate, plan_id)
            return self.plan(plan_id)

    def validate_tasks(self, tasks, context):
        evidence = {e['memory_id'] for e in context['careMemory']['evidence_events']}
        if not isinstance(tasks,list) or not 3<=len(tasks)<=5: raise WorkflowError('计划需有3–5项有效任务',422)
        garden = []
        for t in tasks:
            if not isinstance(t,dict) or t.get('type') not in TYPES or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d',str(t.get('time',''))):
                raise WorkflowError('任务类型或时间无效',422)
            for field in ('title','detail','risk','reason'): text(t.get(field),'任务'+field)
            if medical_safety_guard.is_unsafe(t['title'],t['detail'],t['reason']): raise WorkflowError('任务需保持日常照护范围，请重新整理',422)
            ids = t.get('evidenceIds')
            if not isinstance(ids,list) or not ids or any(not isinstance(i,str) or i not in evidence for i in ids):
                raise WorkflowError('任务缺少有效的已确认记忆证据，请重新生成或核对',422)
            if t.get('module') == 'plantcog':
                duration = t.get('durationMinutes')
                if type(duration) not in {int,float} or not 1<=duration<=15: raise WorkflowError('园艺任务须给出1–15分钟的审核时长',422)
                garden.append(t)
        if not garden: raise WorkflowError('本轮闭环需至少一项标记为园艺共护的任务',422)
        sessions = context['careMemory']['session_support']
        if sessions and not any(set(sessions[-1].get('event_ids', [])) & set(t['evidenceIds']) for t in garden):
            raise WorkflowError('下一轮园艺计划尚未引用最新活动证据，请重新核对',422)
        return tasks

    def _generate(self, plan_id):
        with self.nursing.store() as store:
            row = self.row(store,'v0_loop_plans','plan_id',plan_id)
        context = json.loads(row['context_json'])
        try:
            result = self.rpc('health','/api/generate-plan',context)
            tasks = self.validate_tasks(result['dailyTasks'],context)
            for index,t in enumerate(tasks): t.update(id=f'{plan_id}:{index}',residentId=1001,planDate=row['plan_date'],status='pending')
            stage, error, model = 'draft_ready', None, result.get('model')
        except Exception as exc:
            if not isinstance(exc, WorkflowError):
                # 未预期异常：打印堆栈到启动终端，便于排查；前端仍只看到通用提示。
                traceback.print_exc()
            tasks, stage, error, model = [], 'failed', str(exc) if isinstance(exc,WorkflowError) else '计划生成未完成，请核对配置后重新生成', None
        with self.nursing.store() as store:
            store.execute('UPDATE v0_loop_plans SET stage=?,tasks_json=?,error=?,model=?,revision=revision+1 WHERE plan_id=? AND stage=\'generating\'',(stage,encode(tasks),error,model,plan_id))
            store.commit()

    def edit(self, plan_id, payload):
        with self.lock, self.nursing.store() as store:
            row = self.row(store,'v0_loop_plans','plan_id',plan_id)
            self.check_revision(row,payload,{'draft_ready'})
            context = json.loads(row['context_json'])
            tasks = self.validate_tasks(payload.get('tasks'),context)
            normalized = self.rpc('health','/api/carebridge/validate-plan',{**context,'dailyTasks':tasks})['dailyTasks']
            for index,t in enumerate(normalized): t.update(id=f'{plan_id}:{index}',residentId=1001,planDate=row['plan_date'],status='pending')
            store.execute('UPDATE v0_loop_plans SET tasks_json=?,revision=revision+1,edited=1 WHERE plan_id=?',(encode(normalized),plan_id))
            store.commit()
        return self.plan(plan_id)

    @staticmethod
    def check_revision(row,payload,stages):
        if type(payload.get('revision')) is not int or row['revision']!=payload['revision']:
            raise WorkflowError('记录已更新，请重新打开核对',409)
        if row['stage'] not in stages: raise WorkflowError('当前状态不能执行此操作',409)

    def approve(self, plan_id, payload):
        with self.lock:
            with self.nursing.store() as store:
                row = self.row(store,'v0_loop_plans','plan_id',plan_id)
            if row['stage']=='approved': return self.plan(plan_id)
            self.check_revision(row,payload,{'draft_ready','approving'})
            context, tasks = json.loads(row['context_json']), json.loads(row['tasks_json'])
            self.validate_tasks(tasks,context)
            ledger = self.rpc('health','/api/day?mode=live&date='+row['plan_date'])
            marker = next((h for h in ledger['planHistory'] if h.get('id')==plan_id),None)
            if marker:
                if marker.get('carebridgeHash') != digest(tasks): raise WorkflowError('目标计划内容冲突，停止覆盖',409)
            else:
                if row['stage']=='draft_ready':
                    if ledger['revision']!=row['ledger_revision'] or self.memory_projection(row['plan_date'])[1]!=row['source_version']:
                        raise WorkflowError('照护记忆或计划账本已更新，请基于最新信息重新生成',409)
                    previous = ledger['tasks']
                    # A newly approved plan cannot orphan an activity already started.
                    with self.nursing.store() as store:
                        bound = {r[0] for r in store.execute('SELECT task_id FROM v0_loop_activities')}
                    ledger['tasks']=[t for t in previous if t['residentId']!=1001 or t.get('status')=='completed' or t.get('feedback') or t['id'] in bound]+tasks
                    resident = next((r for r in ledger['residents'] if r['id']==1001),None)
                    if resident is None: raise WorkflowError('目标账本老人身份缺失',409)
                    resident.update(context['resident'])
                    ledger['planHistory'].append({'id':plan_id,'residentId':1001,'planDate':row['plan_date'],'version':1+max([h.get('version',0) for h in ledger['planHistory'] if h.get('residentId')==1001]+[0]),'status':'approved','tasks':tasks,'previousTasks':previous,'source':'carebridge-ai','model':row['model'],'createdAt':now(),'sourceMemoryVersion':row['source_version'],'carebridgeHash':digest(tasks)})
                    with self.nursing.store() as store:
                        store.execute("UPDATE v0_loop_plans SET stage='approving',delivery_json=?,error=NULL WHERE plan_id=?",(encode(ledger),plan_id));store.commit()
                else:
                    ledger = json.loads(row['delivery_json'])
                try:
                    self.rpc('health','/api/day?mode=live&date='+row['plan_date'],ledger)
                except WorkflowError:
                    # Unknown delivery is reconciled by its durable marker on retry.
                    raise WorkflowError('审核投递尚未确认，请点重试审核核对；不会覆盖既有执行记录',503)
                saved = self.rpc('health','/api/day?mode=live&date='+row['plan_date'])
                if not any(h.get('id')==plan_id and h.get('carebridgeHash')==digest(tasks) for h in saved['planHistory']):
                    raise WorkflowError('目标审核回执尚未核实，请重试',503)
            with self.nursing.store() as store:
                store.execute("UPDATE v0_loop_plans SET stage='approved',revision=revision+1,approved_at=?,error=NULL WHERE plan_id=?",(now(),plan_id));store.commit()
            return self.plan(plan_id)

    def activity(self, activity_id):
        with self.nursing.store() as store:
            row=self.row(store,'v0_loop_activities','activity_id',activity_id)
            plan=self.row(store,'v0_loop_plans','plan_id',row['plan_id'])
            imported=store.execute('SELECT normalized_json FROM v0_activity_memory WHERE activity_id=?',(activity_id,)).fetchone()
        result={k:row[k] for k in ('activity_id','plan_id','task_id','session_id','stage','revision','actor','sync_state','error','created_at')}
        result['task']=next(t for t in json.loads(plan['tasks_json']) if t['id']==row['task_id'])
        result['responses']=json.loads(row['responses_json']) if row['responses_json'] else None
        result['confirmation']=json.loads(row['confirm_json']) if row['confirm_json'] else None
        result['ack']=json.loads(row['ack_json']) if row['ack_json'] else None
        result['result']=json.loads(imported[0]) if imported else None
        if row['session_id']:
            session=self.rpc('garden','/api/v1/garden/sessions/'+row['session_id'])
            result.update(session=session,review=session.get('review'),activity_plan=session.get('activity_plan'))
        return result

    def launch(self, plan_id, payload):
        with self.lock:
            plan=self.plan(plan_id)
            if plan['stage']!='approved' or plan['plan_date']!=latest_day():
                raise WorkflowError('请审核今天的计划后再开展本次园艺活动',409)
            task=next((t for t in plan['tasks'] if t['id']==payload.get('task_id') and t.get('module')=='plantcog'),None)
            if not task: raise WorkflowError('请选择已审核的园艺任务',422)
            with self.nursing.store() as store:
                old=store.execute('SELECT activity_id FROM v0_loop_activities WHERE plan_id=? AND task_id=?',(plan_id,task['id'])).fetchone()
                if old: activity_id=old[0]
                else:
                    ledger=self.rpc('health','/api/day?mode=live&date='+plan['plan_date'])
                    target=next((t for t in ledger['tasks'] if t['id']==task['id']),None)
                    if not target or target.get('status')=='completed' or target.get('feedback'): raise WorkflowError('该任务已执行或被替代，不能再次派发',409)
                    activity_id=str(uuid.uuid4())
                    store.execute('INSERT INTO v0_loop_activities(activity_id,plan_id,task_id,stage,revision,actor,created_at) VALUES(?,?,?,\'launching\',1,?,?)',(activity_id,plan_id,task['id'],plan['actor'],now()));store.commit()
            with self.nursing.store() as store: row=self.row(store,'v0_loop_activities','activity_id',activity_id)
            if row['session_id']: return self.activity(activity_id)
            caregiver_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'carebridge:v0:operator:'+plan['actor']))
            created=self.rpc('garden','/api/v1/garden/sessions',{'plant_id':'P-MINT-01','elder_id':RESIDENT_ID,'caregiver_id':caregiver_id,'external_request_id':activity_id})
            session_id=created['session_id']
            self.rpc('garden',f'/api/v1/garden/sessions/{session_id}/activity-plan',{'constraints':{'max_blocks':5,'duration_minutes':task['durationMinutes']}})
            with self.nursing.store() as store:
                store.execute("UPDATE v0_loop_activities SET session_id=?,stage='in_progress',error=NULL WHERE activity_id=?",(session_id,activity_id));store.commit()
            return self.activity(activity_id)

    def responses(self, activity_id, payload):
        with self.lock:
            activity=self.activity(activity_id)
            if activity['stage'] not in {'in_progress','capturing','awaiting_review'}: raise WorkflowError('当前活动不能修改回答',409)
            responses=payload.get('responses')
            if not isinstance(responses,list) or {r.get('block') for r in responses if isinstance(r,dict)}!=set(BLOCKS) or len(responses)!=5:
                raise WorkflowError('请记录观察、回忆、感知、决定和预测五个环节',422)
            checked=[]
            for r in responses:
                if type(r.get('support_level')) is not int or r['support_level'] not in LEVELS: raise WorkflowError('请选择本次实际支持程度',422)
                response=text(r.get('response'),'老人回答或现场观察',500)
                checked.append({'block':r['block'],'support_level':r['support_level'],'response':response})
            duration=payload.get('duration_minutes');limit=payload.get('activity_limit_minutes')
            if type(duration) not in {int,float} or not 0<duration<=120 or type(limit) not in {int,float} or not 0<limit<=15:
                raise WorkflowError('请填写实际活动时长和1–15分钟的下次上限',422)
            if payload.get('completion') not in {'顺利完成','部分完成','未完成'} or payload.get('condition') not in {'状态良好','略有疲劳','需要关注'}:
                raise WorkflowError('请选择本次执行情况和状态',422)
            data={'responses':checked,'duration_minutes':duration,'activity_limit_minutes':limit,'completion':payload['completion'],'condition':payload['condition'],'note':text(payload.get('note'),'护理反馈',1000)}
            encoded=encode(data)
            with self.nursing.store() as store:
                row=self.row(store,'v0_loop_activities','activity_id',activity_id)
                if row['responses_json'] and row['responses_json']!=encoded: raise WorkflowError('回答已发送，重试须使用原内容，避免重复或覆盖',409)
                store.execute("UPDATE v0_loop_activities SET responses_json=?,stage='capturing' WHERE activity_id=?",(encoded,activity_id));store.commit()
            session_id=activity['session_id']; session=activity['session']
            if session['status']=='in_progress':
                for r in checked:
                    body={'response':r['response'],'response_text':r['response'],'support_level':r['support_level'],'confirmed_text':r['response']}
                    if r['block']=='decide': body['choice']=r['response']
                    self.rpc('garden',f'/api/v1/garden/sessions/{session_id}/events',{'block':r['block'],'event_type':'response','external_event_id':activity_id+':'+r['block'],'payload':body})
            self.rpc('garden',f'/api/v1/garden/sessions/{session_id}/complete',{})
            with self.nursing.store() as store:
                store.execute("UPDATE v0_loop_activities SET stage='awaiting_review',error=NULL WHERE activity_id=?",(activity_id,));store.commit()
            return self.activity(activity_id)

    def confirm_activity(self, activity_id, payload):
        with self.lock:
            activity=self.activity(activity_id)
            if activity['stage']=='confirmed': return self.sync(activity_id)
            if activity['stage'] not in {'awaiting_review','confirming'}: raise WorkflowError('请先完成回答并核对园艺审核草稿',409)
            summary=text(payload.get('summary'),'确认摘要')
            actor=text(payload.get('actor'),'确认人称呼',40)
            body={'edited_summary':summary,'confirmed_by':actor,'confirmed_fact_ids':[f['fact_id'] for f in activity['review']['confirmed_activity_facts']]}
            with self.nursing.store() as store:
                row=self.row(store,'v0_loop_activities','activity_id',activity_id)
                if row['confirm_json'] and row['confirm_json']!=encode(body): raise WorkflowError('确认请求已发送，请使用原内容核对回执',409)
                store.execute("UPDATE v0_loop_activities SET stage='confirming',confirm_json=? WHERE activity_id=?",(encode(body),activity_id));store.commit()
            self.rpc('garden',f"/api/v1/garden/sessions/{activity['session_id']}/review/confirm",body)
            return self.sync(activity_id)

    def sync(self, activity_id):
        with self.lock:
            activity=self.activity(activity_id)
            session=activity['session'];review=session.get('review') or {}
            bundle=self.rpc('garden','/api/v1/garden/integration/export')
            exported=next((r for r in bundle.get('to_care_plan_co_creation',[]) if r.get('source_activity_id')==activity['session_id']),None)
            if bundle.get('contract_version')!='0.4' or not exported or exported.get('record_type')!='session_support' or exported.get('human_confirmed') is not True or review.get('status')!='confirmed' or (review.get('participation') or {}).get('human_confirmed') is not True:
                raise WorkflowError('园艺结果尚未获得原模块护工确认，未写入记忆',409)
            if exported.get('resident_id')!=RESIDENT_ID or session.get('elder_id')!=RESIDENT_ID:
                raise WorkflowError('园艺结果老人身份不一致，停止同步',409)
            if not activity['responses'] or not review.get('confirmed_by') or not review.get('confirmed_at'):
                raise WorkflowError('缺少本次回答、确认人或确认时间，停止同步',422)
            for b in exported.get('blocks',[]):
                if b.get('block') not in BLOCKS or type(b.get('support_level')) is not int or b['support_level'] not in LEVELS:
                    raise WorkflowError('园艺支持程度不符合实时0.4契约',422)
            if {b['block'] for b in exported['blocks']}!=set(BLOCKS) or len(exported['blocks'])!=5:
                raise WorkflowError('原模块五个环节尚未完整确认，停止同步',409)
            for response in activity['responses']['responses']:
                actual=next((e for e in session['events'] if e.get('external_event_id')==activity_id+':'+response['block']),None)
                if not actual or actual['payload'].get('response_text')!=response['response'] or actual['payload'].get('support_level')!=response['support_level']:
                    raise WorkflowError('原模块回答与本次录入不一致，请人工核对',409)
            occurred=datetime.fromisoformat(session['created_at']).astimezone(SHANGHAI).isoformat(timespec='seconds')
            confirmed=datetime.fromisoformat(review['confirmed_at']).astimezone(SHANGHAI).isoformat(timespec='seconds')
            if occurred[:10]!=self.plan(activity['plan_id'])['plan_date'] or confirmed<occurred:
                raise WorkflowError('活动日期或时区与本次计划不一致，停止自动入库',409)
            business={'session_support':exported,'confirmed_facts':review['confirmed_activity_facts'],'confirmed_by':review['confirmed_by'],'occurred_at':occurred}
            content_hash=digest(business)
            observation_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'plantcog:intake:'+activity['session_id']))
            event_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'plantcog:event:'+activity['session_id']))
            source_ref='plantcog:session_support:'+activity['session_id']
            normalized={**exported,'activity_id':activity_id,'source_ref':source_ref,'contract_version':'0.4','occurred_at':occurred,'confirmed_by':review['confirmed_by'], 'duration_minutes':activity['responses']['duration_minutes'],'event_ids':[event_id], 'support_scale':'2 independent / 1 guided / 0 assisted_or_incomplete'}
            with self.nursing.store() as store:
                store.execute('BEGIN IMMEDIATE')
                old=store.execute('SELECT content_hash FROM v0_activity_memory WHERE source_activity_id=?',(activity['session_id'],)).fetchone()
                if old:
                    if old[0]!=content_hash: raise WorkflowError('已归档结果出现变化，请人工核对，未覆盖旧证据',409)
                else:
                    note=review['confirmed_summary']+'\n'+exported['participation_summary']
                    store.upsert_intake({'observation_id':observation_id,'observed_at':occurred,'caregiver_id':session['caregiver_id'],'note':note,'synthetic':True,'interactive':True},resolve_status='resolved')
                    store.replace_mentions(observation_id,[{'resident_id':RESIDENT_ID,'display_name':self.master['full_name'],'note_slice':note,'confidence':1}])
                    event={'memory_id':event_id,'resident_id':RESIDENT_ID,'category':'activity','predicate':'本次园艺参与支持','value':exported['participation_summary'],'occurred_at':occurred,'source_excerpt':exported['participation_summary'],'source_observation_ids':[observation_id],'importance':.5,'confidence':1,'status':'human_confirmed','polarity':'neutral'}
                    store.upsert_event(event)
                    states=build_daily_states([],[],[e for e in store.load_events() if e['resident_id']==RESIDENT_ID and e['occurred_at'][:10]==occurred[:10]])
                    for state in states: store.upsert_daily_state(state)
                    store.execute('INSERT INTO v0_activity_memory VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(observation_id,activity_id,activity['session_id'],source_ref,content_hash,encode({'session':session,'export':exported,'contract_version':bundle['contract_version']}),encode(normalized),encode([event_id]),review['confirmed_by'],occurred,confirmed,now()))
                store.execute("UPDATE v0_loop_activities SET stage='confirmed',sync_state=CASE WHEN sync_state='acknowledged' THEN sync_state ELSE 'memory_saved' END,error=NULL WHERE activity_id=?",(activity_id,));store.commit()
            try:
                self._feedback(activity,normalized)
            except WorkflowError as failure:
                with self.nursing.store() as store:
                    store.execute('UPDATE v0_loop_activities SET error=? WHERE activity_id=?',('记忆已更新，计划反馈待同步：'+str(failure),activity_id));store.commit()
            return self.activity(activity_id)

    def _feedback(self, activity, normalized):
        plan=self.plan(activity['plan_id']);day=plan['plan_date']
        ledger=self.rpc('health','/api/day?mode=live&date='+day)
        feedback_id='garden-feedback:'+activity['activity_id']
        existing=next((f for f in ledger['feedbacks'] if f['id']==feedback_id),None)
        if not existing:
            task=next((t for t in ledger['tasks'] if t['id']==activity['task_id']),None)
            if not task or task.get('feedback') or task.get('status')=='completed': raise WorkflowError('执行反馈关联冲突，请人工核对',409)
            data=activity['responses']
            ledger['feedbacks'].append({'id':feedback_id,'taskId':task['id'],'residentId':1001,'planDate':day,'taskType':task['type'],'taskTitle':task['title'],'completion':data['completion'],'condition':data['condition'],'activityLimitMinutes':data['activity_limit_minutes'],'note':data['note']+'；'+normalized['participation_summary'],'sourceActivityId':activity['session_id'],'createdAt':now()})
            self.rpc('health','/api/day?mode=live&date='+day,ledger)
        saved=self.rpc('health','/api/day?mode=live&date='+day)
        ack=next((f for f in saved['feedbacks'] if f['id']==feedback_id and f['taskId']==activity['task_id'] and f.get('sourceActivityId')==activity['session_id']),None)
        if not ack: raise WorkflowError('反馈目标回执尚未核对',503)
        with self.nursing.store() as store:
            store.execute("UPDATE v0_loop_activities SET sync_state='acknowledged',ack_json=?,error=NULL WHERE activity_id=?",(encode({'memory_event_ids':normalized['event_ids'],'source_ref':normalized['source_ref'],'feedback_id':feedback_id,'ledger_revision':saved['revision']}),activity['activity_id']));store.commit()
