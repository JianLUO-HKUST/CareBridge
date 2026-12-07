"""Date isolation and local HTTP boundary checks for phase 2."""
import json
import threading
import tempfile
import unittest
import urllib.error
import urllib.request

from portal_server import PortalData, RESIDENT_ID, create_server
from nursing import NursingService, latest_day
import manage
from pathlib import Path


class SharedHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = PortalData()

    def test_all_dates_exclude_future_activity(self):
        for row in self.data.daily:
            day = row['date']
            activities = self.data.activities(day)
            self.assertTrue(all(x['activity_time'][:10] <= day for x in activities['garden']))
            self.assertTrue(all(x['started_at'][:10] <= day for x in activities['rhythm']))
            self.assertTrue(all(x['date'] <= day for x in self.data.overview(day)['recent_daily']))

    def test_scenarios_and_identity(self):
        for day in ('2026-08-18', '2026-08-23', '2026-08-28'):
            result = self.data.overview(day)
            self.assertEqual(result['resident']['resident_id'], RESIDENT_ID)
            self.assertEqual(result['daily']['date'], day)
            self.assertTrue(all(t['residentId'] == 1001 for t in result['plan']['tasks']))
            self.assertNotIn('careMemory', result['plan'])
        self.assertIsNone(self.data.overview('2026-08-30')['plan'])

    def test_pending_records_remain_pending(self):
        result = self.data.overview('2026-08-30')
        self.assertEqual(result['pending_count'], 2)
        self.assertTrue(all(x['draft']['confirmed_at'] is None for x in self.data.records('2026-08-30')))

    def test_invalid_dates_rejected(self):
        for value in ('2099-08-31', '2026-08-99', '2026-8-28', '2025-08-28', '', None):
            with self.assertRaises(ValueError): self.data.overview(value)

    def test_new_record_dates_do_not_reuse_old_daily_statistics(self):
        self.assertEqual(self.data.valid_day(latest_day()), latest_day())
        result = self.data.overview('2026-09-07')
        self.assertIsNone(result['daily'])
        self.assertIsNone(result['plan'])
        self.assertEqual(result['recent_daily'], [])


class PortalHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='portal-test-', dir=manage.RUNTIME_ROOT)
        manage.prepare(Path(cls.temp.name))
        cls.server = create_server(0, health_port=0, garden_port=0, nursing_service=NursingService(Path(cls.temp.name) / 'carememory.sqlite'))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'
        cls.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.temp.cleanup()

    def get(self, path, method='GET'):
        try:
            response = self.opener.open(urllib.request.Request(self.base + path, method=method), timeout=3)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, response.read(), response.headers

    def send_json(self, path, method, payload=None):
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers = {'Origin': self.base}
        if data is not None:
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            response = self.opener.open(req, timeout=3)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read().decode('utf-8'))

    def test_static_and_head(self):
        self.assertEqual(self.get('/')[0], 200)
        status, _, headers = self.get('/assets/app.js')
        self.assertEqual(status, 200)
        self.assertTrue(headers.get('Content-Type', '').startswith('application/javascript'))
        status, body, headers = self.get('/', 'HEAD')
        self.assertEqual((status, body), (200, b''))
        self.assertGreater(int(headers['Content-Length']), 0)

    def test_boundary_and_no_writes(self):
        for path in ('/../launch.py', '/%2e%2e/launch.py', '/api/v0/residents/other/timeline', '/workbench/unknown'):
            self.assertEqual(self.get(path)[0], 404, path)
        self.assertEqual(self.get('/api/v0/records', 'POST')[0], 405)
        self.assertEqual(self.get('/api/v0/overview?as_of=2099-08-31')[0], 400)

    def test_timeline_and_scope(self):
        status, body, _ = self.get(f'/api/v0/residents/{RESIDENT_ID}/timeline?as_of=2026-08-18')
        self.assertEqual(status, 200)
        self.assertTrue(all(x['occurred_at'][:10] <= '2026-08-18' for x in json.loads(body)['items']))
        self.assertFalse(json.loads(self.get('/api/v0/health')[1])['cross_module_loop_connected'])

    def test_resident_profile_override_and_items_crud(self):
        original_room = PortalData().master['room']
        status, res = self.send_json('/api/v0/resident/profile?as_of=2026-08-28', 'PATCH', {
            'room': '2号楼 208室',
            'bed': 'B床',
            'preferences': '喜欢听粤曲\n下午晒太阳',
            'dentition_diet': '清淡软食，少盐',
        })
        self.assertEqual(status, 200)
        self.assertEqual(res['resident']['room'], '2号楼 208室')
        self.assertEqual(res['resident']['preferences'], ['喜欢听粤曲', '下午晒太阳'])
        # Overview returns runtime override while static dataset stays untouched
        _, ov_raw, _ = self.get('/api/v0/overview?as_of=2026-08-28')
        ov = json.loads(ov_raw)
        self.assertEqual(ov['resident']['room'], '2号楼 208室')
        self.assertEqual(ov['resident']['health_background']['dentition_diet'], '清淡软食，少盐')
        self.assertEqual(PortalData().master['room'], original_room)

        # Invalid category rejected
        bad_status, _ = self.send_json('/api/v0/resident/items?as_of=2026-08-28', 'POST', {
            'title': '测试事项', 'category': 'unknown', 'item_date': '2026-08-28',
        })
        self.assertEqual(bad_status, 422)

        # Create -> List -> Toggle Done -> Delete
        st, created = self.send_json('/api/v0/resident/items?as_of=2026-08-28', 'POST', {
            'title': '女儿下午三点来探视', 'category': 'visit', 'item_date': '2026-08-28', 'note': '提前准备温水',
        })
        self.assertEqual(st, 201)
        item_id = created['item_id']
        self.assertEqual(created['category_zh'], '家属探视')
        self.assertEqual(created['status'], 'open')

        _, list_raw, _ = self.get('/api/v0/resident/items?as_of=2026-08-28')
        items = json.loads(list_raw)['items']
        self.assertTrue(any(x['item_id'] == item_id for x in items))

        st, updated = self.send_json(f'/api/v0/resident/items/{item_id}?as_of=2026-08-28', 'PATCH', {'status': 'done'})
        self.assertEqual(st, 200)
        self.assertEqual(updated['status'], 'done')

        st, deleted = self.send_json(f'/api/v0/resident/items/{item_id}?as_of=2026-08-28', 'DELETE')
        self.assertEqual(st, 200)
        self.assertTrue(deleted['deleted'])
        _, list_after, _ = self.get('/api/v0/resident/items?as_of=2026-08-28')
        self.assertFalse(any(x['item_id'] == item_id for x in json.loads(list_after)['items']))

    def test_recent_daily_merges_runtime_activity_minutes(self):
        _, before_raw, _ = self.get('/api/v0/overview?as_of=2026-08-28')
        before_day = next(x for x in json.loads(before_raw)['recent_daily'] if x['date'] == '2026-08-28')
        base_mins = before_day['activity_minutes']
        with self.server.nursing.store() as store:
            store.upsert_intake({
                'observation_id': 'obs_act_test',
                'resident_id': RESIDENT_ID,
                'observed_at': '2026-08-28T15:00:00+08:00',
                'modality': 'text',
                'note': '园艺活动测试',
                'synthetic': True,
                'interactive': True,
            })
            store.execute(
                'INSERT OR REPLACE INTO v0_activity_memory VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                ('obs_act_test', 'act_1', 'src_1', 'plantcog:session_support:src_1', 'h1', '{}',
                 json.dumps({'duration_minutes': 12}), '[]', '张护工', '2026-08-28T15:00:00+08:00',
                 '2026-08-28T15:20:00+08:00', '2026-08-28T15:20:00+08:00'),
            )
            store.commit()
        _, after_raw, _ = self.get('/api/v0/overview?as_of=2026-08-28')
        after_day = next(x for x in json.loads(after_raw)['recent_daily'] if x['date'] == '2026-08-28')
        self.assertEqual(after_day['activity_minutes'], base_mins + 12)

    def test_residents_create_edit_and_items_isolation(self):
        status, raw, _ = self.get('/api/v0/residents?as_of=2026-08-28')
        self.assertEqual(status, 200)
        initial = json.loads(raw)['items']
        self.assertEqual(len(initial), 1)
        self.assertEqual(initial[0]['full_name'], '王桂芳')

        st, created_body = self.send_json('/api/v0/residents?as_of=2026-08-28', 'POST', {
            'full_name': '李建国',
            'sex': '男',
            'birth_date': '1945-03-12',
            'admission_date': '2026-08-28',
            'room': '2号楼 208室',
            'bed': 'B床',
            'care_level': '二级护理',
            'preferred_spoken_language': '普通话',
            'emergency_relationship': '儿子',
            'emergency_display_name': '李先生',
            'preferences': '下象棋\n听京剧',
        })
        self.assertEqual(st, 201)
        new_res = created_body['resident']
        new_id = new_res['resident_id']
        self.assertEqual(new_res['full_name'], '李建国')
        self.assertEqual(new_res['preferences'], ['下象棋', '听京剧'])

        _, list_raw, _ = self.get('/api/v0/residents?as_of=2026-08-28')
        roster = json.loads(list_raw)['items']
        self.assertEqual(len(roster), 2)
        self.assertTrue(any(x['resident_id'] == new_id and x['full_name'] == '李建国' for x in roster))

        # Edit new resident without affecting primary resident
        st, upd = self.send_json(f'/api/v0/resident/profile?as_of=2026-08-28&resident_id={new_id}', 'PATCH', {
            'room': '2号楼 209室',
            'care_level': '一级护理',
        })
        self.assertEqual(st, 200)
        self.assertEqual(upd['resident']['room'], '2号楼 209室')
        self.assertEqual(upd['resident']['care_level'], '一级护理')

        # Items are isolated per resident_id
        st, item = self.send_json(f'/api/v0/resident/items?as_of=2026-08-28&resident_id={new_id}', 'POST', {
            'title': '上午完成入院体检',
            'category': 'followup',
            'item_date': '2026-08-28',
        })
        self.assertEqual(st, 201)
        _, new_items_raw, _ = self.get(f'/api/v0/resident/items?as_of=2026-08-28&resident_id={new_id}')
        _, primary_items_raw, _ = self.get('/api/v0/resident/items?as_of=2026-08-28')
        self.assertTrue(any(x['item_id'] == item['item_id'] for x in json.loads(new_items_raw)['items']))
        self.assertFalse(any(x['item_id'] == item['item_id'] for x in json.loads(primary_items_raw)['items']))

        st, deleted = self.send_json(f"/api/v0/resident/items/{item['item_id']}?as_of=2026-08-28&resident_id={new_id}", 'DELETE')
        self.assertEqual(st, 200)
        self.assertTrue(deleted['deleted'])

    def test_profile_modules_patch_independently(self):
        _, raw, _ = self.get('/api/v0/overview?as_of=2026-08-28')
        before = json.loads(raw)['resident']
        st, upd = self.send_json('/api/v0/resident/profile?as_of=2026-08-28', 'PATCH', {'dentition_diet': '软烂少盐'})
        self.assertEqual(st, 200)
        after = upd['resident']
        self.assertEqual(after['health_background']['dentition_diet'], '软烂少盐')
        self.assertEqual(after['room'], before['room'])
        self.assertEqual(after['preferences'], before['preferences'])
        self.assertEqual(after['mobility']['usual'], before['mobility']['usual'])
        st, upd = self.send_json('/api/v0/resident/profile?as_of=2026-08-28', 'PATCH', {'preferences': ''})
        self.assertEqual(st, 200)
        self.assertEqual(upd['resident']['preferences'], [])
        self.assertEqual(upd['resident']['health_background']['dentition_diet'], '软烂少盐')


if __name__ == '__main__':
    unittest.main()
