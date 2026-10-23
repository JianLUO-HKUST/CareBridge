"""Baseline isolation and data preservation checks; no model/network usage."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('v0_manage', HERE / 'manage.py')
manage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manage)


class BaselineTests(unittest.TestCase):
    def setUp(self):
        parent = HERE / 'runtime' / 'tests'
        parent.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.runtime = Path(self.temp.name).resolve()
        self.assertTrue(self.runtime.is_relative_to((HERE / 'runtime').resolve()))

    def tearDown(self):
        self.temp.cleanup()

    def test_repeat_preparation_preserves_identity_and_does_not_duplicate(self):
        first = manage.prepare(self.runtime)
        second = manage.prepare(self.runtime)
        self.assertEqual(first['new_source_intakes'], 30)
        self.assertEqual(second['new_source_intakes'], 0)
        self.assertEqual(second['counts'], {'residents': 1, 'intakes': 30, 'events': 0, 'facts': 0, 'trends': 0})
        self.assertEqual(second['resident']['full_name'], '王桂芳')
        self.assertIsNone(second['runtime_services_connected'])
        self.assertEqual(second['service_status'], 'check_live_api')

    def test_new_nursing_record_survives_preparation(self):
        manage.prepare(self.runtime)
        with closing(sqlite3.connect(self.runtime / 'carememory.sqlite')) as conn, conn:
            conn.execute("INSERT INTO intakes (observation_id,observed_at,note,synthetic) VALUES (?,?,?,?)", ('test-extra', '2026-08-28T19:50:00+08:00', '合成新录入：记录必须保留。', 1))
        result = manage.prepare(self.runtime)
        self.assertEqual(result['counts']['intakes'], 31)
        with closing(sqlite3.connect(self.runtime / 'carememory.sqlite')) as conn, conn:
            self.assertEqual(conn.execute('SELECT note FROM intakes WHERE observation_id=?', ('test-extra',)).fetchone()[0], '合成新录入：记录必须保留。')

    def test_unowned_database_is_untouched(self):
        path = self.runtime / 'carememory.sqlite'
        path.write_bytes(b'not a managed database')
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'not owned'):
            manage.prepare(self.runtime)
        self.assertEqual(path.read_bytes(), before)

    def test_resident_conflict_is_not_silently_overwritten(self):
        manage.prepare(self.runtime)
        with closing(sqlite3.connect(self.runtime / 'carememory.sqlite')) as conn, conn:
            conn.execute('UPDATE residents SET full_name=?', ('另一位合成老人',))
        with self.assertRaisesRegex(ValueError, 'identity conflict'):
            manage.prepare(self.runtime)
        with closing(sqlite3.connect(self.runtime / 'carememory.sqlite')) as conn, conn:
            self.assertEqual(conn.execute('SELECT full_name FROM residents').fetchone()[0], '另一位合成老人')

    def test_modified_original_note_is_not_silently_overwritten(self):
        manage.prepare(self.runtime)
        with closing(sqlite3.connect(self.runtime / 'carememory.sqlite')) as conn, conn:
            conn.execute("UPDATE intakes SET note='合成原文已被编辑' WHERE observation_id=(SELECT observation_id FROM intakes LIMIT 1)")
        with self.assertRaisesRegex(ValueError, 'source note differs'):
            manage.prepare(self.runtime)

    def test_source_drift_is_detected(self):
        path = self.runtime / 'fixture.json'
        path.write_bytes(b'{"version":1}')
        entries = [{'path':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}]
        manage.verify_files(self.runtime, entries)
        path.write_bytes(b'{"version":2}')
        with self.assertRaisesRegex(ValueError, 'Source changed'):
            manage.verify_files(self.runtime, entries)

    def test_path_escape_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Invalid manifest path'):
            manage.verify_files(self.runtime, [{'path':'../outside.json','sha256':'0'*64}])


if __name__ == '__main__':
    unittest.main(verbosity=2)
