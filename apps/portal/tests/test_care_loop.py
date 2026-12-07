"""Real Node module integration, isolated data; model output is a labelled fixture."""
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import launch
import manage
import paths
from care_loop import CareLoop, BLOCKS
from nursing import NursingService, RESIDENT_ID, WorkflowError, latest_day, now
from portal_server import PortalData


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='loop-test-', dir=manage.RUNTIME_ROOT)
        self.root = Path(self.temp.name)
        manage.prepare(self.root)
        self.service = NursingService(self.root / 'carememory.sqlite')
        self.children = []
        self.log = (self.root / 'nodes.log').open('w', encoding='utf-8')
        self.addCleanup(self.cleanup_resources)
        ports = [port(), port()]
        env = {k:v for k,v in os.environ.items() if not k.startswith(('OPENAI_', 'DEEPSEEK_', 'SUPABASE_', 'AI_', 'GARDEN_AI_'))}
        env.update(
            HOST='127.0.0.1',
            AI_PROVIDER='mock',
            NODE_PATH=str(paths.NODE_MODULES_DIR),
            OPENAI_API_KEY='',
            HEALTH_PLAN_DATA_FILE=str(self.root / 'ledger.json'),
            PLANTCOG_DATA_DIR=str(self.root / 'plantcog'),
            CAREBRIDGE_DATASET_DIR=str(paths.dataset_dir()),
        )
        for cwd, script, endpoint, number in [
            (paths.HEALTH_PLAN_DIR, 'server.js', '/api/health', ports[0]),
            (paths.PLANTCOG_DIR, 'server/index.js', '/api/v1/garden/meta/health', ports[1]),
        ]:
            child = subprocess.Popen([launch.find_node(), script], cwd=cwd, env={**env, 'PORT':str(number)}, stdout=self.log, stderr=self.log, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.children.append(child)
            launch.wait_ready(f'http://127.0.0.1:{number}{endpoint}', child)
        self.loop = CareLoop(self.service, PortalData().master, *ports)
        self.day = latest_day()
        row = self.service.create(dict(resident_id=RESIDENT_ID, observed_at=now(), note='【隔离测试】观察薄荷', caregiver_label='测试护工', idempotency_key=str(uuid.uuid4()), generate_draft=False))
        row = self.service.save_draft(row['observation_id'],row['revision'],[dict(category='activity',predicate='活动观察',value='观察薄荷',source_excerpt='观察薄荷')])
        self.service.confirm(row['observation_id'], row['revision'])

    def cleanup_resources(self):
        for child in self.children:
            child.terminate()
            child.wait(timeout=10)
        self.log.close()
        self.service.close()
        self.temp.cleanup()

    def generated(self):
        original = self.loop.rpc
        def fixture(module, path, payload=None):
            if path != '/api/generate-plan': return original(module,path,payload)
            sessions = payload['careMemory']['session_support']
            # Same-second events have UUID tie order, not semantic recency.
            evidence = sessions[-1]['event_ids'][0] if sessions else payload['careMemory']['evidence_events'][-1]['memory_id']
            return {'model':'isolated-test-fixture','dailyTasks':[dict(type='认知训练' if i==0 else '情绪陪伴',time=f'{10+i}:00',title='观察薄荷' if i==0 else '轻松交流',detail='坐姿观察，5分钟，随时休息',risk='留意疲劳',reason='根据已确认的活动观察安排',evidenceIds=[evidence],feedbackIds=[],module='plantcog' if i==0 else None,durationMinutes=5) for i in range(3)]}
        with patch.object(self.loop,'rpc',side_effect=fixture):
            row = self.loop.generate(self.day,{'request_key':str(uuid.uuid4()),'actor':'测试护工'})
            for _ in range(100):
                row = self.loop.plan(row['plan_id'])
                if row['stage']!='generating': break
                time.sleep(.03)
        self.assertEqual(row['stage'],'draft_ready',row.get('error'))
        return row

    def test_real_modules_confirmation_retry_and_feedback(self):
        plan = self.generated()
        plan = self.loop.approve(plan['plan_id'],{'revision':plan['revision']})
        activity = self.loop.launch(plan['plan_id'],{'task_id':plan['tasks'][0]['id']})
        repeated = self.loop.launch(plan['plan_id'],{'task_id':plan['tasks'][0]['id']})
        self.assertEqual(activity['session_id'], repeated['session_id'])
        replacement = self.generated()
        self.loop.approve(replacement['plan_id'],{'revision':replacement['revision']})
        ledger = self.loop.rpc('health','/api/day?mode=live&date='+self.day)
        self.assertTrue(any(t['id']==activity['task_id'] for t in ledger['tasks']))
        with self.assertRaises(WorkflowError): self.loop.sync(activity['activity_id'])
        payload = dict(responses=[dict(block=b,response='【测试回答】'+b,support_level=1) for b in BLOCKS],duration_minutes=5,activity_limit_minutes=5,completion='顺利完成',condition='状态良好',note='【隔离测试】活动后平稳')
        reviewed = self.loop.responses(activity['activity_id'], payload)
        reviewed = self.loop.responses(activity['activity_id'], payload)
        self.assertEqual(len(reviewed['session']['events']),5)
        self.assertEqual(self.service.memory(self.day)['event_count'],1)
        with patch.object(self.loop,'_feedback',side_effect=WorkflowError('模拟目标暂时离线',503)):
            pending = self.loop.confirm_activity(activity['activity_id'],{'summary':'【隔离测试】五环节经引导完成','actor':'测试护工'})
        self.assertEqual(pending['sync_state'],'memory_saved')
        self.assertEqual(self.service.memory(self.day)['event_count'],2)
        result = self.loop.sync(activity['activity_id'])
        self.assertEqual(result['sync_state'],'acknowledged',result.get('error'))
        self.loop.sync(activity['activity_id'])
        self.assertEqual(self.service.memory(self.day)['event_count'],2)
        ledger = self.loop.rpc('health','/api/day?mode=live&date='+self.day)
        self.assertEqual(len(ledger['feedbacks']),1)
        self.assertEqual(ledger['tasks'][0]['status'],'completed')
        next_plan = self.generated()
        self.assertNotEqual(next_plan['source_version'],plan['source_version'])
        self.assertIn(result['ack']['memory_event_ids'][0],next_plan['tasks'][0]['evidenceIds'])
        self.loop.approve(next_plan['plan_id'],{'revision':next_plan['revision']})
        ledger = self.loop.rpc('health','/api/day?mode=live&date='+self.day)
        self.assertTrue(any(t['id']==plan['tasks'][0]['id'] and t['status']=='completed' for t in ledger['tasks']))
        self.assertEqual(len(ledger['feedbacks']),1)

    def test_changed_memory_blocks_stale_approval_and_missing_model_is_honest(self):
        plan = self.generated()
        with patch.object(self.loop,'memory_projection',return_value=({},'changed')):
            with self.assertRaises(WorkflowError) as error:
                self.loop.approve(plan['plan_id'],{'revision':plan['revision']})
        self.assertEqual(error.exception.status,409)
        row = self.loop.generate(self.day,{'request_key':str(uuid.uuid4()),'actor':'测试护工'})
        for _ in range(100):
            row = self.loop.plan(row['plan_id'])
            if row['stage']!='generating': break
            time.sleep(.03)
        self.assertEqual(row['stage'],'failed')
        self.assertEqual(row['tasks'],[])


class BackfilledActivityProjectionTests(unittest.TestCase):
    """回填格式的园艺记录（normalized_json 无 event_ids）也必须能投影并通过校验。"""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='loop-backfill-test-', dir=manage.RUNTIME_ROOT)
        self.addCleanup(self.temp.cleanup)
        manage.prepare(Path(self.temp.name))
        self.service = NursingService(Path(self.temp.name) / 'carememory.sqlite')
        self.addCleanup(self.service.close)
        self.loop = CareLoop(self.service, PortalData().master, 0, 0)

    def test_backfilled_session_gets_event_ids_and_validates(self):
        day = latest_day()
        row = self.service.create(dict(resident_id=RESIDENT_ID, observed_at=now(), note='【隔离测试】观察薄荷', caregiver_label='测试护工', idempotency_key=str(uuid.uuid4()), generate_draft=False))
        row = self.service.save_draft(row['observation_id'], row['revision'], [dict(category='activity', predicate='活动观察', value='观察薄荷', source_excerpt='观察薄荷')])
        self.service.confirm(row['observation_id'], row['revision'])
        event_id = self.service.memory(day)['events'][0]['memory_id']
        # 模拟回填写入：normalized_json 不含 event_ids，只有 event_ids_json 列有值。
        normalized = {'activity_id': 'GA-TEST-001', 'plant_name': '薄荷', 'duration_minutes': 5, 'included_in_daily_activity_minutes': True, 'occurred_at': now(), 'participation_summary': '回填测试'}
        with self.service.store() as store:
            ts = now()
            store.execute('INSERT INTO v0_activity_memory(observation_id,activity_id,source_activity_id,source_ref,content_hash,raw_json,normalized_json,event_ids_json,actor,occurred_at,confirmed_at,imported_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                          (row['observation_id'], 'GA-TEST-001', 'GA-TEST-001', 'backfill:test', 'hash', '{}', json.dumps(normalized, ensure_ascii=False), json.dumps([event_id]), '值班护工', ts, ts, ts))
            store.commit()
        projection, _ = self.loop.memory_projection(day)
        self.assertEqual(projection['session_support'][-1]['event_ids'], [event_id])
        tasks = [dict(type=t, time=tm, title='观察薄荷', detail='坐姿观察，5分钟', risk='留意疲劳', reason='根据已确认的活动观察安排', evidenceIds=[event_id], feedbackIds=[], module=m, durationMinutes=5 if m else None)
                 for t, tm, m in [('身体活动', '10:00', 'plantcog'), ('状态观察', '08:30', None), ('情绪陪伴', '14:00', None)]]
        self.assertEqual(len(self.loop.validate_tasks(tasks, {'careMemory': projection})), 3)


if __name__ == '__main__': unittest.main()
