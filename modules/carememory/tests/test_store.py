import sys
import tempfile
import unittest
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import PROFILES, RESIDENT_WANG, generate_observations
from carememory.ids import daily_state_biz_id, intake_biz_id
from carememory.pipeline import build_daily_states, extract_events_from_intakes
from carememory.store import SCHEMA_PATH, MemoryStore, age_years, copy_database, public_name


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.tmp.name) / "carememory.sqlite"
        self.store = MemoryStore.connect(self.db_path)

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_residents_roundtrip_and_age(self) -> None:
        self.store.replace_residents(PROFILES)
        self.store.commit()
        rows = self.store.load_residents(as_of="2026-08-30")
        wang = next(row for row in rows if row["resident_id"] == RESIDENT_WANG)
        self.assertEqual(wang["full_name"], "王秀兰")
        self.assertEqual(wang["form_of_address"], "王奶奶")
        self.assertEqual(wang["birth_date"], "1944-03-12")
        self.assertEqual(wang["sex"], "女")
        self.assertEqual(wang["room"], "201")
        uuid.UUID(wang["resident_id"])
        pk = [row[1] for row in self.store.execute("PRAGMA table_info(residents)").fetchall() if row[5]]
        self.assertEqual(pk, ["id"])
        self.assertEqual(age_years("1944-03-12", "2026-08-30"), 82)
        self.assertEqual(public_name(wang), "王秀兰")
        columns = [row[1] for row in self.store.execute("PRAGMA table_info(residents)").fetchall()]
        self.assertNotIn("age", columns)
        self.assertIn("full_name", columns)

    def test_intake_mentions_and_unresolved(self) -> None:
        self.store.replace_residents(PROFILES)
        intake = {
            "observation_id": "obs_1",
            "observed_at": "2026-08-21T16:30:00+08:00",
            "caregiver_id": "cg_01",
            "note": "王奶奶未参加手工活动。",
            "synthetic": True,
        }
        self.store.upsert_intake(intake, resolve_status="resolved")
        self.store.replace_mentions(
            "obs_1",
            [{"resident_id": RESIDENT_WANG, "display_name": "王奶奶", "source_excerpt": "王奶奶", "note_slice": intake["note"], "confidence": 0.95}],
        )
        unresolved = {
            "observation_id": "obs_x",
            "observed_at": "2026-08-06T16:30:00+08:00",
            "note": "她今天没怎么吃。",
            "synthetic": True,
        }
        self.store.upsert_intake(unresolved, resolve_status="unresolved", unresolved_reason="no_roster_name_in_note")
        self.store.commit()
        loaded = {row["observation_id"]: row for row in self.store.load_intakes()}
        self.assertEqual(len(loaded["obs_1"]["mentions"]), 1)
        self.assertEqual(loaded["obs_1"]["mentions"][0]["resident_id"], RESIDENT_WANG)
        misses = self.store.load_unresolved_mentions()
        self.assertEqual(misses[0]["reason"], "no_roster_name_in_note")
        self.assertEqual(misses[0]["note"], unresolved["note"])

    def test_event_daily_state_evidence_roundtrip(self) -> None:
        self.store.replace_residents(PROFILES)
        observations = generate_observations()
        self.store.replace_intakes(observations)
        events, _unresolved = extract_events_from_intakes(observations, PROFILES)
        for event in events:
            self.store.upsert_event(event)
        states = build_daily_states(observations, PROFILES, events)
        self.store.replace_daily_states(states)
        self.store.commit()
        loaded_events = self.store.load_events()
        sample = next(row for row in loaded_events if row["predicate"] == "care_record_incomplete")
        self.assertEqual(sample["source_observation_ids"], [intake_biz_id("li", "20260812")])
        loaded_states = {row["state_id"]: row for row in self.store.load_daily_states()}
        wang = loaded_states[daily_state_biz_id(RESIDENT_WANG, "2026-08-22")]
        self.assertTrue(wang["event_ids"])
        dimensions = {item["dimension"] for item in wang["signals"]}
        self.assertIn("activity", dimensions)
        self.assertTrue(any(item["polarity"] == "concerning" for item in wang["signals"]))

    def test_fact_trend_follow_up_and_fork_copy(self) -> None:
        self.store.replace_residents(PROFILES)
        intake = {
            "observation_id": "obs_a",
            "observed_at": "2026-08-21T16:30:00+08:00",
            "note": "王奶奶表示疲倦",
            "synthetic": True,
        }
        self.store.upsert_intake(intake)
        event = {
            "memory_id": "event_r_wang_20260821_01",
            "resident_id": RESIDENT_WANG,
            "category": "activity",
            "predicate": "reported_fatigue",
            "value": "true",
            "occurred_at": "2026-08-21T16:30:00+08:00",
            "source_excerpt": "表示疲倦",
            "source_observation_ids": ["obs_a"],
            "importance": 0.7,
            "confidence": 0.9,
            "polarity": "concerning",
            "status": "active",
        }
        self.store.upsert_event(event)
        state = {
            "state_id": "state_r_wang_20260821",
            "resident_id": RESIDENT_WANG,
            "date": "2026-08-21",
            "event_ids": [event["memory_id"]],
            "observation_ids": ["obs_a"],
            "signals": [{"dimension": "activity", "polarity": "concerning", "event_ids": [event["memory_id"]]}],
        }
        self.store.upsert_daily_state(state)
        cluster = {
            "cluster_id": "cluster_1",
            "resident_id": RESIDENT_WANG,
            "category": "activity",
            "predicate": "reported_fatigue",
            "value": "true",
            "event_ids": [event["memory_id"]],
            "observation_ids": ["obs_a"],
            "dates": ["2026-08-21"],
            "first_date": "2026-08-21",
            "last_date": "2026-08-21",
            "support_count": 1,
            "status": "active",
            "role": "current",
            "fact_id": "fact_1",
            "llm_generated": True,
        }
        fact = {
            "memory_id": "fact_1",
            "resident_id": RESIDENT_WANG,
            "predicate": "reported_fatigue",
            "value": "true",
            "fact_type": "routine",
            "valid_from": "2026-08-21",
            "valid_to": None,
            "support_count": 1,
            "confidence": 0.7,
            "relation": "new",
            "status": "candidate",
            "as_of": "2026-08-21",
            "cluster_id": "cluster_1",
            "evidence_event_ids": [event["memory_id"]],
            "evidence_observation_ids": ["obs_a"],
        }
        self.store.upsert_fact_cluster(cluster)
        self.store.upsert_fact(fact)
        trend = {
            "memory_id": "trend_1",
            "resident_id": RESIDENT_WANG,
            "dimension": "activity",
            "direction": "down",
            "window_start": "2026-08-21",
            "window_end": "2026-08-24",
            "detected_on": "2026-08-23",
            "severity": "medium",
            "status": "active",
            "content": "活动减少",
            "confidence": 0.8,
            "algorithm_version": "test",
            "cluster_id": "tc_1",
            "evidence_state_ids": ["state_r_wang_20260821"],
            "evidence_memory_ids": [event["memory_id"]],
        }
        t_cluster = {
            "cluster_id": "tc_1",
            "resident_id": RESIDENT_WANG,
            "dimension": "activity",
            "direction": "down",
            "state_ids": ["state_r_wang_20260821"],
            "event_ids": [event["memory_id"]],
            "dates": ["2026-08-21"],
            "first_date": "2026-08-21",
            "last_date": "2026-08-21",
            "support_count": 1,
            "status": "active",
            "role": "current",
            "trend_id": "trend_1",
            "llm_generated": True,
        }
        self.store.upsert_trend_cluster(t_cluster)
        self.store.upsert_trend(trend)
        task = {
            "follow_up_id": "follow_up_1",
            "resident_id": RESIDENT_WANG,
            "title": "核实活动减少",
            "priority": "medium",
            "question_to_confirm": "是否仍疲倦？",
            "suggested_action": "下一班观察活动参与",
            "due_date": "2026-08-24",
            "created_at": "2026-08-23T16:30:00+08:00",
            "status": "pending_review",
            "review_status": "pending",
            "trigger_memory_ids": ["trend_1"],
        }
        self.store.upsert_follow_up(task)
        self.store.commit()

        loaded_fact = self.store.load_facts()[0]
        self.assertEqual(loaded_fact["evidence_event_ids"], [event["memory_id"]])
        loaded_trend = self.store.load_trends()[0]
        self.assertEqual(loaded_trend["evidence_state_ids"], ["state_r_wang_20260821"])
        loaded_task = self.store.load_follow_ups()[0]
        self.assertEqual(loaded_task["trigger_memory_ids"], ["trend_1"])

        fork = Path(self.tmp.name) / "fork.sqlite"
        self.store.close()
        copy_database(self.db_path, fork)
        forked = MemoryStore.connect(fork)
        try:
            wang = next(row for row in forked.load_residents() if row["resident_id"] == RESIDENT_WANG)
            self.assertEqual(wang["full_name"], "王秀兰")
            self.assertEqual(len(forked.load_events()), 1)
        finally:
            forked.close()
        self.store = MemoryStore.connect(self.db_path)

    def test_schema_keeps_business_memory_global_and_adds_agent_audit(self) -> None:
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        self.assertNotIn("CREATE TABLE runs", sql)
        self.assertNotIn("CREATE TABLE IF NOT EXISTS runs", sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS agent_runs", sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS approval_requests", sql)
        tables = [
            "meta",
            "residents",
            "intakes",
            "intake_mentions",
            "events",
            "daily_states",
            "daily_state_signals",
            "fact_clusters",
            "facts",
            "trend_clusters",
            "trends",
            "follow_ups",
            "evidence_link",
            "errors",
        ]
        for table in tables:
            self.assertIn(f"-- 表：{table}", sql)
        self.assertIn("-- 真实姓名", sql)
        self.assertIn("-- 出生日期", sql)
        self.assertIn("-- 院内称呼", sql)
        self.assertIn("物理主键", sql)
        self.assertIn("业务主键", sql)
        self.assertIn("不设 source_kind", sql)
        columns = [row[1] for row in self.store.execute("PRAGMA table_info(events)").fetchall()]
        self.assertNotIn("run_id", columns)

    def test_optional_jsonl_export(self) -> None:
        self.store.replace_residents(PROFILES)
        self.store.upsert_event(
            {
                "memory_id": "event_r_wang_20260821_01",
                "resident_id": RESIDENT_WANG,
                "category": "activity",
                "predicate": "reported_fatigue",
                "value": "true",
                "occurred_at": "2026-08-21T16:30:00+08:00",
                "source_excerpt": "表示疲倦",
                "source_observation_ids": [],
                "status": "active",
            }
        )
        self.store.commit()
        dump = Path(self.tmp.name) / "dump"
        paths = self.store.export_jsonl(dump)
        self.assertTrue(paths["llm_events.jsonl"].exists())
        text = paths["llm_events.jsonl"].read_text(encoding="utf-8")
        self.assertIn("event_r_wang_20260821_01", text)

    def test_reconnect_does_not_drop_rows_when_schema_version_behind(self) -> None:
        self.store.replace_residents(PROFILES)
        self.store.commit()
        self.store.execute("PRAGMA user_version = 0")
        self.store.commit()
        self.store.close()
        self.store = MemoryStore.connect(self.db_path)
        self.assertGreater(self.store.count("residents"), 0)
        self.assertEqual(self.store.execute("PRAGMA user_version").fetchone()[0], 7)

    def test_daily_state_summary_roundtrip(self) -> None:
        self.store.replace_residents(PROFILES)
        self.store.upsert_daily_state(
            {
                "state_id": "state_r_wang_20260821",
                "resident_id": RESIDENT_WANG,
                "date": "2026-08-21",
                "summary_text": "当日可观察情况：未参加手工活动。",
                "signals": [{"dimension": "activity", "polarity": "concerning"}],
                "event_ids": [],
                "observation_ids": [],
            }
        )
        self.store.commit()
        loaded = self.store.load_daily_states()[0]
        self.assertEqual(loaded["summary_text"], "当日可观察情况：未参加手工活动。")
        columns = {row[1] for row in self.store.execute("PRAGMA table_info(daily_states)").fetchall()}
        self.assertIn("summary_text", columns)


if __name__ == "__main__":
    unittest.main()
