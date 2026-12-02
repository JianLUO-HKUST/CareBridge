"""Unit tests for shared interactive demo service helpers."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import PROFILES, RESIDENT_WANG  # noqa: E402
from carememory.demo_service import InteractiveDemoSession, _avatar_char, _day_label, _time_label  # noqa: E402
from carememory.store import MemoryStore, public_name  # noqa: E402
from carememory.web_app import create_app  # noqa: E402


class _Pipe:
    store = None


def _seed_live(root: Path, *, extra_profile: dict | None = None) -> Path:
    data = root / "data"
    data.mkdir(parents=True)
    (data / "derived").mkdir(parents=True, exist_ok=True)
    db = data / "carememory.sqlite"
    store = MemoryStore.connect(db)
    profile = extra_profile or PROFILES[0]
    store.replace_residents([profile])
    store.upsert_intake(
        {
            "observation_id": "obs_1",
            "observed_at": "2026-08-21T16:30:00+08:00",
            "caregiver_id": "cg_01",
            "note": "王奶奶未参加手工活动。",
            "synthetic": True,
            "interactive": False,
        },
        resolve_status="resolved",
    )
    store.replace_mentions(
        "obs_1",
        [
            {
                "resident_id": RESIDENT_WANG,
                "display_name": "王奶奶",
                "source_excerpt": "王奶奶",
                "note_slice": "王奶奶未参加手工活动。",
                "confidence": 0.95,
            }
        ],
    )
    store.upsert_event(
        {
            "memory_id": "event_r_wang_20260821_01",
            "resident_id": RESIDENT_WANG,
            "category": "activity",
            "predicate": "skipped_handicraft",
            "value": "true",
            "occurred_at": "2026-08-21T16:30:00+08:00",
            "source_excerpt": "未参加手工活动",
            "source_observation_ids": ["obs_1"],
            "importance": 0.7,
            "confidence": 0.9,
            "polarity": "concerning",
        }
    )
    store.upsert_fact_cluster(
        {
            "cluster_id": "fc1",
            "resident_id": RESIDENT_WANG,
            "category": "activity",
            "predicate": "prefers_handicraft",
            "value": "true",
            "status": "active",
            "role": "current",
            "support_count": 2,
            "first_date": "2026-08-01",
            "last_date": "2026-08-21",
            "event_ids": ["event_r_wang_20260821_01"],
            "fact_id": "fact_r_wang_prefers_handicraft",
        }
    )
    store.upsert_fact(
        {
            "memory_id": "fact_r_wang_prefers_handicraft",
            "resident_id": RESIDENT_WANG,
            "predicate": "prefers_handicraft",
            "value": "true",
            "fact_type": "preference",
            "valid_from": "2026-08-01",
            "status": "candidate",
            "confidence": 0.8,
            "as_of": "2026-08-21",
            "cluster_id": "fc1",
        }
    )
    store.upsert_daily_state(
        {
            "state_id": "state_r_wang_20260821",
            "resident_id": RESIDENT_WANG,
            "date": "2026-08-21",
            "summary_text": "当日可观察情况：未参加手工活动。",
            "signals": [{"dimension": "activity", "polarity": "concerning", "event_ids": ["event_r_wang_20260821_01"]}],
            "event_ids": ["event_r_wang_20260821_01"],
            "observation_ids": ["obs_1"],
        }
    )
    store.upsert_daily_state(
        {
            "state_id": "state_r_wang_20260830",
            "resident_id": RESIDENT_WANG,
            "date": "2026-08-30",
            "summary_text": "当日可观察情况：活动参与仍偏少。",
            "signals": [{"dimension": "activity", "polarity": "concerning"}],
            "event_ids": [],
            "observation_ids": [],
        }
    )
    store.upsert_trend(
        {
            "memory_id": "trend_r_wang_activity_01",
            "resident_id": RESIDENT_WANG,
            "dimension": "activity",
            "direction": "down",
            "window_start": "2026-08-21",
            "window_end": "2026-08-30",
            "detected_on": "2026-08-23",
            "severity": "medium",
            "status": "active",
            "content": "王奶奶近日活动参与下降，建议在活动安排中加强观察。",
            "confidence": 0.7,
        }
    )
    store.upsert_follow_up(
        {
            "follow_up_id": "fu_wang_activity_01",
            "resident_id": RESIDENT_WANG,
            "title": "关注活动参与情况",
            "priority": "high",
            "question_to_confirm": "今日是否仍回避手工活动？",
            "suggested_action": "班次内观察并温和邀请参与。",
            "due_date": "2026-08-31",
            "created_at": "2026-08-30T16:30:00+08:00",
            "status": "pending_review",
            "review_status": "approved",
            "trigger_memory_ids": ["trend_r_wang_activity_01"],
        }
    )
    store.commit()
    store.close()
    return db


class DemoServiceHelperTests(unittest.TestCase):
    def test_avatar_and_time_label(self):
        self.assertEqual(_avatar_char("王奶奶"), "王")
        self.assertEqual(_time_label("2026-08-31T16:30:00+08:00"), "08-31 16:30")
        self.assertEqual(_time_label("2026-08-31"), "2026-08-31")
        self.assertEqual(_day_label("2026-08-31"), "8月31日")

    def test_structured_diff_and_draft_helpers(self):
        before = {"events": {}, "facts": {}, "trends": {}, "tasks": {}}
        after = {
            "events": {
                "e1": {
                    "predicate": "参加活动",
                    "value": "是",
                    "category": "activity",
                    "source_excerpt": "上午参加手工",
                    "importance": 0.6,
                    "confidence": 0.9,
                }
            },
            "facts": {},
            "trends": {},
            "tasks": {"t1": {"title": "核实记录", "priority": "medium"}},
        }
        change = InteractiveDemoSession._structured_diff(
            before, after, {"resident_id": RESIDENT_WANG, "display_name": "王奶奶"}
        )
        self.assertEqual(change["display_name"], "王奶奶")
        self.assertEqual(change["events"][0]["category_zh"], "活动")
        self.assertEqual(change["follow_ups"][0]["title"], "核实记录")


class DemoServiceSqliteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)
        _seed_live(self.root)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _session(self, **kwargs) -> InteractiveDemoSession:
        return InteractiveDemoSession(
            project_root=self.root,
            pipeline=_Pipe(),
            config_ok=False,
            as_of="2026-08-31",
            **kwargs,
        )

    def test_sqlite_only_lists_residents_and_work_records(self):
        session = self._session()
        self.assertEqual(session.source, "sqlite")
        self.assertGreaterEqual(session.status()["event_count"], 1)
        cards = session.list_residents()
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["display_name"], "王秀兰")
        self.assertIn("活动参与下降", cards[0]["highlight"])
        detail = session.get_resident_detail(RESIDENT_WANG)
        self.assertTrue(detail["life_records"])
        self.assertTrue(detail["life_days"])
        self.assertEqual(detail["life_days"][0]["date"], "2026-08-30")
        self.assertIn("summary_text", detail["life_days"][0])
        self.assertTrue(detail["weekly_brief"]["overview"])
        self.assertTrue(detail["weekly_brief"]["dimensions"])
        self.assertTrue(detail["weekly_brief"]["evidence_trends"])
        self.assertNotIn("positive", json.dumps(detail["weekly_brief"], ensure_ascii=False).lower())
        self.assertNotIn("积极", detail["weekly_brief"]["overview"])
        records = session.list_work_records()
        self.assertEqual(records[0]["observation_id"], "obs_1")
        work = session.get_work_record("obs_1")
        self.assertIn("未参加手工活动", work["note"])
        self.assertEqual(work["related_residents"][0]["display_name"], "王秀兰")

    def test_agent_handoff_completes_without_approval(self):
        session = self._session()
        before = len(session.store.load_follow_ups())
        run = session.start_agent_run(
            {
                "input": "生成本班交班摘要",
                "resident_id": RESIDENT_WANG,
                "operation": "handoff",
            }
        )
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["result"]["approval_status"], "not_required")
        self.assertTrue(run["result"]["handoff"]["evidence_capsule"]["evidence"])
        self.assertEqual(len(session.store.load_follow_ups()), before)
        session.finish()

    def test_agent_write_waits_for_approval_then_creates_once(self):
        session = self._session()
        before = len(session.store.load_follow_ups())
        run = session.start_agent_run(
            {
                "input": "生成交班摘要并创建跟进任务",
                "resident_id": RESIDENT_WANG,
                "operation": "create_follow_up",
            }
        )
        self.assertEqual(run["status"], "awaiting_approval")
        self.assertEqual(run["approval"]["status"], "pending")
        self.assertEqual(len(session.store.load_follow_ups()), before)

        # Rebuild the runtime to prove the SQLite checkpoint survives a process-like restart.
        session._agent_runtime.close()
        session._agent_runtime = None

        completed = session.resume_agent_run(
            run["run_id"],
            {"approved": True, "decided_by": "shift-lead", "note": "同意创建"},
        )
        self.assertEqual(completed["status"], "completed")
        self.assertTrue(completed["result"]["verification"]["verified"])
        self.assertEqual(len(session.store.load_follow_ups()), before + 1)
        calls = session.store.execute(
            "SELECT COUNT(*) AS n FROM tool_calls WHERE run_id = ? AND tool_name = 'create_care_task'",
            (run["run_id"],),
        ).fetchone()
        self.assertEqual(calls["n"], 1)
        session.finish()

    def test_agent_rejected_write_does_not_create_task(self):
        session = self._session()
        before = len(session.store.load_follow_ups())
        run = session.start_agent_run(
            {
                "input": "提出跟进任务供审核",
                "resident_id": RESIDENT_WANG,
                "operation": "create_follow_up",
            }
        )
        rejected = session.resume_agent_run(
            run["run_id"],
            {"approved": False, "decided_by": "shift-lead", "note": "证据暂不足"},
        )
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["approval"]["status"], "rejected")
        self.assertEqual(len(session.store.load_follow_ups()), before)
        session.finish()

    def test_weekly_brief_effective_window(self):
        session = self._session()
        brief = session.build_weekly_behavior_brief(RESIDENT_WANG, "2026-08-31")
        self.assertEqual(brief["window_start"], "2026-08-25")
        self.assertEqual(brief["window_end"], "2026-08-31")
        self.assertTrue(brief["evidence_trends"])
        self.assertEqual(brief["evidence_trends"][0]["window_end"], "2026-08-30")

    def test_ask_reads_store_trends(self):
        session = self._session()
        run = session.start_agent_run({"input": "王奶奶最近有什么变化？", "operation": "answer"})
        answer = run["result"]["answer"]
        self.assertIn("活动参与下降", answer["answer_text"] + str(answer.get("claims") or {}))

    def test_review_fact_updates_store_and_portrait(self):
        session = self._session()
        pending = session.list_pending_facts()
        self.assertEqual(pending[0]["memory_id"], "fact_r_wang_prefers_handicraft")
        result = session.review_fact("fact_r_wang_prefers_handicraft", "confirm")
        self.assertTrue(result["ok"])
        facts = session.store.load_facts()
        confirmed = next(row for row in facts if row["memory_id"] == "fact_r_wang_prefers_handicraft")
        self.assertEqual(confirmed["status"], "confirmed")
        detail = session.get_resident_detail(RESIDENT_WANG)
        self.assertTrue(any(row["status"] == "confirmed" for row in detail["facts"]))
        portrait_prefs = [row.get("text", "") for row in (detail.get("portrait") or {}).get("preferences") or []]
        self.assertTrue(
            any(row.get("source") == "fact" for row in (detail.get("portrait") or {}).get("preferences") or [])
            or any("手工" in text for text in portrait_prefs)
        )
        self.assertEqual(session.pending_fact_count(), 0)

    def test_list_today_follow_ups(self):
        session = self._session()
        items = session.list_today_follow_ups()
        self.assertTrue(items)
        self.assertIn("title", items[0])
        self.assertIn("display_name", items[0])
        self.assertTrue(all(str(row.get("due_date") or "") <= "2026-08-31" for row in items if row.get("due_date")))
        self.assertTrue(all(str(row.get("due_date") or "2026-08-28") >= "2026-08-28" for row in items if row.get("due_date")))

    def test_init_does_not_overwrite_live_residents(self):
        generated = self.root / "data" / "generated"
        generated.mkdir(parents=True, exist_ok=True)
        conflicting = {
            "resident_id": RESIDENT_WANG,
            "display_name": "王奶奶",
            "age": 82,
            "mobility": "文件里的行动描述",
            "preferences": ["被覆盖的偏好"],
        }
        (generated / "profiles.json").write_text(
            __import__("json").dumps([conflicting], ensure_ascii=False), encoding="utf-8"
        )
        session = self._session()
        wang = session.profiles_by_id[RESIDENT_WANG]
        self.assertEqual(public_name(wang), "王秀兰")
        self.assertNotEqual(wang.get("mobility"), "文件里的行动描述")
        detail = session.get_resident_detail(RESIDENT_WANG)
        self.assertIn("可独立缓慢行走", detail["profile"]["mobility"])

    def test_submit_note_writes_intake_without_llm(self):
        session = self._session()
        result = session.submit_note("王奶奶今天精神尚可，上午参加了手工活动。")
        self.assertTrue(result["ok"])
        self.assertFalse(result["pipeline_ran"])
        intakes = {row["observation_id"]: row for row in session.store.load_intakes()}
        written = [row for row in intakes.values() if row.get("interactive")]
        self.assertEqual(len(written), 1)
        self.assertEqual(written[0]["resolve_status"], "resolved")
        records = session.list_work_records()
        self.assertTrue(any(row["author"] == "张护工" for row in records))

    def test_unresolved_note_still_writes_intake(self):
        session = self._session()
        result = session.submit_note("她今天没怎么吃。")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "unresolved")
        unresolved = [row for row in session.store.load_intakes() if row.get("resolve_status") == "unresolved"]
        self.assertEqual(len(unresolved), 1)
        self.assertTrue(unresolved[0]["interactive"])


class AgentWebApiTests(unittest.TestCase):
    def test_start_query_and_resume_agent_run(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(project_root=root, as_of="2026-08-31").test_client()
            started_response = client.post(
                "/api/agent/runs",
                json={
                    "input": "生成交班并创建跟进任务",
                    "resident_id": RESIDENT_WANG,
                    "operation": "create_follow_up",
                },
            )
            self.assertEqual(started_response.status_code, 201)
            started = started_response.get_json()
            self.assertEqual(started["status"], "awaiting_approval")

            queried = client.get(f"/api/agent/runs/{started['run_id']}")
            self.assertEqual(queried.status_code, 200)
            self.assertEqual(queried.get_json()["approval"]["status"], "pending")

            resumed = client.post(
                f"/api/agent/runs/{started['run_id']}/decision",
                json={"approved": True, "decided_by": "shift-lead"},
            )
            self.assertEqual(resumed.status_code, 200)
            self.assertEqual(resumed.get_json()["status"], "completed")
            client.post("/api/session/finish")


if __name__ == "__main__":
    unittest.main()
