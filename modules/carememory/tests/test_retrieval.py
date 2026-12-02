import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import PROFILES, RESIDENT_WANG, write_demo_data
from carememory.pipeline import run_rule_comparison
from carememory.retrieval import TypeAwareRetriever, render_baseline_response
from carememory.store import MemoryStore


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        write_demo_data(root / "generated")
        run_dir = root / "derived" / "testrun"
        run_dir.mkdir(parents=True)
        run_rule_comparison(root / "generated", run_dir)
        cls.retriever = TypeAwareRetriever(root, run_id="testrun", router_mode="keyword")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_trend_and_handoff_use_different_data_types(self):
        plan = self.retriever.plan("王奶奶为什么被提醒活动下降？下一班应该注意什么？", as_of="2026-08-24")
        context = self.retriever.retrieve(plan)
        self.assertIn("explain_trend", plan.intents)
        self.assertIn("handoff_action", plan.intents)
        self.assertIn("follow_up", plan.memory_kinds)
        self.assertEqual(context["follow_ups"][0]["status_as_of"], "open")
        self.assertGreater(len(context["events"]), 1)
        self.assertTrue(context["trends"])
        self.assertIn(context["trends"][0]["status"], {"active", "improving", "resolved", "candidate", "monitoring"})

    def test_low_steps_do_not_create_li_activity_trend(self):
        context = self.retriever.retrieve(self.retriever.plan("李爷爷最近有什么变化？", as_of="2026-08-30"))
        activity_trends = [row for row in context["trends"] if row.get("dimension") == "activity"]
        self.assertFalse(activity_trends)
        self.assertIn("轮椅", context["profile"]["mobility"])

    def test_query_without_resident_requires_clarification(self):
        self.assertTrue(self.retriever.plan("最近有什么变化？").clarification_needed)

    def test_template_renders_trend_and_handoff_sections(self):
        context = self.retriever.retrieve(
            self.retriever.plan("王奶奶为什么被提醒活动下降？下一班应该注意什么？", as_of="2026-08-24")
        )
        text = render_baseline_response(context)
        self.assertIn("【风险/变化】", text)
        self.assertIn("【待跟进】", text)
        self.assertIn("照护跟进信息，非医疗诊断。", text)

    def test_template_renders_facts_for_preference(self):
        context = self.retriever.retrieve(self.retriever.plan("王奶奶偏好什么？", as_of="2026-08-24"))
        text = render_baseline_response(context)
        self.assertIn("【长期事实】", text)

    def test_template_clarification_has_no_memory_sections(self):
        context = self.retriever.retrieve(self.retriever.plan("最近有什么变化？", as_of="2026-08-24"))
        text = render_baseline_response(context)
        self.assertNotIn("【风险/变化】", text)
        self.assertIn("请明确", text)

    def test_kind_params_limit_events(self):
        plan = self.retriever.plan("王奶奶哪天有记录？", as_of="2026-08-24")
        self.assertEqual(plan.event_scope, "recent")
        self.assertIn("event", plan.memory_kinds)
        limited = type(plan)(**{**plan.__dict__, "kind_params": {**plan.kind_params, "event": {**plan.kind_params["event"], "limit": 1}}})
        context = self.retriever.retrieve(limited)
        self.assertLessEqual(len(context["events"]), 1)


class SqliteRetrievalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "carememory.sqlite"
        self.store = MemoryStore.connect(self.db_path)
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
                "importance": 0.75,
                "confidence": 0.9,
                "polarity": "concerning",
                "status": "active",
            }
        )
        self.store.upsert_event(
            {
                "memory_id": "event_r_wang_20260825_01",
                "resident_id": RESIDENT_WANG,
                "category": "activity",
                "predicate": "did_not_participate",
                "value": "group_activity",
                "occurred_at": "2026-08-25T16:30:00+08:00",
                "source_excerpt": "未参加手工活动",
                "importance": 0.7,
                "confidence": 0.9,
                "polarity": "concerning",
                "status": "active",
            }
        )
        self.store.upsert_fact(
            {
                "memory_id": "fact_1",
                "resident_id": RESIDENT_WANG,
                "predicate": "prefers_handicraft",
                "value": "true",
                "fact_type": "preference",
                "valid_from": "2026-08-01",
                "valid_to": None,
                "status": "confirmed",
                "confidence": 0.9,
            }
        )
        self.store.commit()
        self.retriever = TypeAwareRetriever(PROJECT_ROOT / "data", db_path=self.db_path, router_mode="keyword")

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def test_legal_name_resolves_from_sqlite(self) -> None:
        plan = self.retriever.plan("王秀兰哪天有记录？", as_of="2026-08-24")
        self.assertEqual(plan.resident_id, RESIDENT_WANG)
        context = self.retriever.retrieve(plan)
        self.assertEqual(context["profile"]["full_name"], "王秀兰")
        self.assertEqual(context["profile"]["display_name"], "王秀兰")
        event_ids = {row["memory_id"] for row in context["events"]}
        self.assertIn("event_r_wang_20260821_01", event_ids)
        self.assertNotIn("event_r_wang_20260825_01", event_ids)

    def test_form_of_address_still_matches(self) -> None:
        plan = self.retriever.plan("王奶奶偏好什么？", as_of="2026-08-24")
        self.assertEqual(plan.resident_id, RESIDENT_WANG)
        context = self.retriever.retrieve(plan)
        self.assertTrue(context["facts"])
        self.assertEqual(context["facts"][0]["predicate"], "prefers_handicraft")


if __name__ == "__main__":
    unittest.main()
