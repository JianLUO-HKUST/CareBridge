"""Review, persistence, retry and concurrency checks against isolated databases."""
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import manage
from nursing import DeepSeekEventExtractor, MemoryStore, NursingService, RESIDENT_ID, WorkflowError
from portal_server import create_server


class NursingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='nursing-test-', dir=manage.V0 / 'runtime')
        self.path = Path(self.temp.name)
        manage.prepare(self.path)
        self.service = NursingService(self.path / 'carememory.sqlite')

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def payload(self, note='上午在活动室观察薄荷，主动说想再看看新叶。'):
        return dict(resident_id=RESIDENT_ID, observed_at='2026-08-28T10:00:00+08:00', note=note, caregiver_label='测试护工', idempotency_key=str(uuid.uuid4()), generate_draft=False)

    def draft(self, row, value='观察薄荷'):
        return self.service.save_draft(row['observation_id'], row['revision'], [dict(category='activity', predicate='活动观察', value=value, source_excerpt='观察薄荷')])

    def count(self, table):
        with closing(sqlite3.connect(self.service.db)) as conn:
            return conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]

    def test_raw_idempotency_and_no_early_memory(self):
        payload = self.payload()
        first = self.service.create(payload)
        self.assertEqual(first['observation_id'], self.service.create(payload)['observation_id'])
        self.assertEqual(self.count('intakes'), 31)
        payload['note'] = '修改后的另一个内容'
        with self.assertRaises(WorkflowError) as err: self.service.create(payload)
        self.assertEqual(err.exception.status, 409)
        self.draft(first)
        self.assertEqual(self.count('events'), 0)
        self.assertEqual(self.count('daily_states'), 0)

    def test_confirm_retry_restart_and_evidence(self):
        row = self.draft(self.service.create(self.payload()))
        result = self.service.confirm(row['observation_id'], row['revision'])
        repeated = self.service.confirm(row['observation_id'], row['revision'])
        self.assertEqual(result['confirmation'], repeated['confirmation'])
        self.assertEqual(self.count('events'), 1)
        self.assertEqual(self.count('facts'), 0)
        self.service.close()
        self.service = NursingService(self.path / 'carememory.sqlite')
        memory = self.service.memory('2026-08-28')
        self.assertEqual(memory['event_count'], 1)
        self.assertEqual(memory['events'][0]['sources'][0]['note'], self.payload()['note'])
        self.assertEqual(memory['events'][0]['sources'][0]['caregiver_label'], '测试护工')
        self.assertEqual(self.service.memory('2026-08-27')['event_count'], 0)
        with self.assertRaises(WorkflowError): self.service.get(row['observation_id'], '2026-08-27')

    def test_revisions_and_locked_confirmation(self):
        first = self.service.create(self.payload())
        second = self.draft(first)
        third = self.draft(second, value='在活动室观察薄荷')
        with self.assertRaises(WorkflowError): self.service.confirm(third['observation_id'], second['revision'])
        self.assertEqual(self.count('events'), 0)
        self.service.confirm(third['observation_id'], third['revision'])
        with self.assertRaises(WorkflowError): self.draft(third)
        self.assertEqual(self.count('v0_nursing_revisions'), 2)

    def test_atomic_rollback_and_day_merge(self):
        row = self.draft(self.service.create(self.payload()))
        with patch.object(MemoryStore, 'upsert_daily_state', side_effect=RuntimeError('injected write failure')):
            with self.assertRaises(RuntimeError): self.service.confirm(row['observation_id'], row['revision'])
        self.assertEqual(self.count('events'), 0)
        self.assertEqual(self.service.get(row['observation_id'])['stage'], 'draft_ready')
        self.service.confirm(row['observation_id'], row['revision'])
        another = self.draft(self.service.create(self.payload()))
        self.service.confirm(another['observation_id'], another['revision'])
        self.assertEqual(self.count('events'), 2)
        self.assertEqual(self.count('daily_states'), 1)
        state = self.service.memory('2026-08-28')['daily_states'][0]
        self.assertEqual(len(state['event_ids']), 2)
        self.assertEqual(len(state['observation_ids']), 2)

    def test_concurrent_confirm_is_once(self):
        row = self.draft(self.service.create(self.payload()))
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda _: self.service.confirm(row['observation_id'], row['revision']), range(5)))
        self.assertTrue(all(r['confirmation'] == results[0]['confirmation'] for r in results))
        self.assertEqual(self.count('events'), 1)

    def test_validation_and_selected_resident(self):
        payload = self.payload()
        payload['resident_id'] = 'other'
        with self.assertRaises(WorkflowError): self.service.create(payload)
        payload = self.payload(); payload['observed_at'] = '2026-08-28T10:00:00'
        with self.assertRaises(WorkflowError): self.service.create(payload)
        row = self.service.create(self.payload())  # deliberately contains no name
        base = dict(category='activity', predicate='活动观察', value='观察薄荷', source_excerpt='观察薄荷')
        for change in ({'source_excerpt':'原文没有的证据'}, {'confidence':float('nan')}, {'category':'diagnosis'}, {'value':'确诊疾病'}):
            with self.assertRaises(WorkflowError): self.service.save_draft(row['observation_id'], row['revision'], [{**base, **change}])
        self.assertEqual(self.count('events'), 0)
        with self.assertRaises(WorkflowError): self.service.confirm(row['observation_id'], row['revision'])

    def wait_extract(self, row):
        started = self.service.start_extract(row['observation_id'], row['revision'])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = self.service.get(started['observation_id'])
            if result['stage'] != 'extracting': return result
            time.sleep(.02)
        self.fail('test extractor timed out')

    def test_extractor_candidates_need_confirmation(self):
        class Client:
            def complete_json(_, messages, **kwargs):
                data = json.loads(messages[-1]['content'])
                return {'events':[dict(category='activity', predicate='活动观察', value='观察薄荷', source_excerpt='观察薄荷', occurred_at=data['observed_at'], source_observation_id=data['observation_id'], importance=.5,confidence=.9)]}
        self.service.extractor = DeepSeekEventExtractor(Client())
        row = self.wait_extract(self.service.create(self.payload()))
        self.assertEqual(row['stage'], 'draft_ready')
        self.assertEqual(row['draft_origin'], 'llm')
        self.assertEqual(self.count('events'), 0)
        row = self.draft(row, value='在活动室观察薄荷')
        self.assertEqual(row['draft_origin'], 'llm_edited')
        self.assertEqual(self.count('v0_nursing_revisions'), 2)
        self.service.confirm(row['observation_id'], row['revision'])
        self.assertEqual(self.count('events'), 1)

    def test_failure_keeps_raw_and_manual_recovery(self):
        class Broken:
            def extract(_, observation): raise RuntimeError('provider failure fake-secret-must-not-leak')
        self.service.extractor = Broken()
        row = self.wait_extract(self.service.create(self.payload()))
        self.assertEqual(row['stage'], 'extraction_failed')
        self.assertNotIn('fake-secret', json.dumps(row))
        self.assertEqual(self.count('intakes'), 31)
        self.assertEqual(self.count('events'), 0)
        row = self.draft(row)
        self.service.confirm(row['observation_id'], row['revision'])
        self.assertEqual(self.count('events'), 1)

    def test_one_owner_and_interrupted_job_recovery(self):
        row = self.service.create(self.payload())
        with self.assertRaises(WorkflowError): NursingService(self.service.db)
        with self.service.store() as store:
            store.execute("UPDATE v0_nursing SET stage='extracting' WHERE observation_id=?", (row['observation_id'],))
            store.commit()
        self.service.close()
        self.service = NursingService(self.path / 'carememory.sqlite')
        recovered = self.service.get(row['observation_id'])
        self.assertEqual(recovered['stage'], 'extraction_failed')
        self.assertIn('中断', recovered['error'])
        self.assertEqual(self.count('events'), 0)

    def test_missing_model_keeps_note_and_no_fake_draft(self):
        with patch.dict(os.environ, {'DEEPSEEK_API_KEY':''}):
            result = self.wait_extract(self.service.create(self.payload()))
        self.assertEqual(result['stage'], 'extraction_failed')
        self.assertEqual(result['events'], [])
        self.assertIn('尚未配置', result['error'])
        self.assertEqual(self.count('events'), 0)

    def test_http_review_path_and_cross_origin(self):
        server = create_server(0, nursing_service=self.service)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f'http://127.0.0.1:{server.server_port}'
        def post(path, data, origin=None):
            headers = {'Content-Type':'application/json'}
            if origin: headers['Origin'] = origin
            try: response = opener.open(urllib.request.Request(base + path + '?as_of=2026-08-28', data=json.dumps(data).encode(), headers=headers), timeout=5)
            except urllib.error.HTTPError as error: response = error
            with response: return response.status, json.load(response)
        try:
            self.assertEqual(post('/api/v0/nursing/intakes', self.payload(), 'https://unrelated.example')[0], 403)
            status, row = post('/api/v0/nursing/intakes', self.payload())
            self.assertEqual(status, 201)
            root = '/api/v0/nursing/intakes/' + row['observation_id']
            event = dict(category='activity',predicate='活动观察',value='观察薄荷',source_excerpt='观察薄荷')
            status, draft = post(root+'/draft', {'revision':row['revision'],'events':[event]})
            self.assertEqual(status, 200)
            status, confirmed = post(root+'/confirm', {'revision':draft['revision']})
            self.assertEqual(status, 200)
            self.assertEqual(confirmed['stage'], 'confirmed')
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)


if __name__ == '__main__': unittest.main()
