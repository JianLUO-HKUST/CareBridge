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
        cls.temp = tempfile.TemporaryDirectory(prefix='portal-test-', dir=manage.V0 / 'runtime')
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


if __name__ == '__main__':
    unittest.main()
