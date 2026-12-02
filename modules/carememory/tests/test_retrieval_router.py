import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.retrieval import TypeAwareRetriever
from carememory.retrieval_router import LLMRetrievalRouter, normalize_plan, validate_router_output


class FakeClient:
    def __init__(self, value):
        self.value = value
        self.kwargs = None

    def complete_json(self, messages, *, max_tokens=None, model=None, thinking=False):
        self.kwargs = {"max_tokens": max_tokens, "model": model, "thinking": thinking}
        return self.value


class BrokenClient:
    def complete_json(self, messages, *, max_tokens=None, model=None, thinking=False):
        raise RuntimeError("network unavailable")


class RetrievalRouterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = PROJECT_ROOT / "data"
        cls.residents = [{"resident_id": "r_wang", "display_name": "王奶奶"}, {"resident_id": "r_li", "display_name": "李爷爷"}]

    def _valid(self):
        return {
            "resident_id": "r_wang",
            "intents": ["explain_trend", "handoff_action"],
            "as_of": "2026-08-24",
            "state_days": 7,
            "memory_kinds": ["profile", "trend", "daily_state", "event", "follow_up"],
            "event_scope": "linked_only",
            "raw_evidence_mode": "excerpt_only",
            "clarification_needed": False,
            "clarification_question": None,
        }

    def test_llm_router_plans_combined_chinese_request(self):
        router = LLMRetrievalRouter(FakeClient(self._valid()))
        plan = router.route("王奶奶为什么活动下降，下一班要跟进什么？", as_of="2026-08-24", residents=self.residents, run_id="demo")
        self.assertEqual(plan.router_source, "llm")
        self.assertIn("handoff_action", plan.intents)
        self.assertEqual(plan.event_scope, "linked_only")
        self.assertIn("follow_up", plan.memory_kinds)
        self.assertTrue(plan.kind_params)

    def test_normalize_fills_missing_min_kinds(self):
        plan = normalize_plan(
            resident_id="r_wang",
            intents=["handoff_action"],
            as_of="2026-08-24",
            state_days=3,
            memory_kinds=["profile"],
            event_scope="linked_only",
            router_source="llm",
        )
        self.assertIn("follow_up", plan.memory_kinds)
        self.assertIn("trend", plan.memory_kinds)
        self.assertEqual(plan.kind_params["follow_up"]["statuses_as_of"], ["open"])

    def test_schema_rejects_future_or_unsafe_output(self):
        invalid = self._valid()
        invalid["state_days"] = 15
        with self.assertRaises(ValueError):
            validate_router_output(invalid, as_of="2026-08-24", residents=self.residents)
        invalid = self._valid()
        invalid["intents"] = ["diagnosis"]
        with self.assertRaises(ValueError):
            validate_router_output(invalid, as_of="2026-08-24", residents=self.residents)

    def test_auto_falls_back_after_llm_error(self):
        retriever = TypeAwareRetriever(self.root, router=LLMRetrievalRouter(BrokenClient()), router_mode="auto")
        plan = retriever.plan("王奶奶最近有什么变化？", as_of="2026-08-24")
        self.assertEqual(plan.router_source, "fallback")
        self.assertTrue(plan.memory_kinds)

    def test_missing_resident_returns_clarification_not_guess(self):
        retriever = TypeAwareRetriever(self.root, router_mode="keyword")
        context = retriever.retrieve(retriever.plan("最近有什么变化？", as_of="2026-08-24"))
        self.assertTrue(context["clarification_needed"])
        self.assertEqual(context["router_audit"]["returned_counts"], {})

    def test_plan_kinds_limit_evidence_returned(self):
        value = {
            "resident_id": "r_wang",
            "intents": ["preference"],
            "as_of": "2026-08-24",
            "state_days": 3,
            "memory_kinds": ["profile", "fact"],
            "event_scope": "linked_only",
            "raw_evidence_mode": "excerpt_only",
            "clarification_needed": False,
            "clarification_question": None,
        }
        retriever = TypeAwareRetriever(self.root, router=LLMRetrievalRouter(FakeClient(value)), router_mode="llm")
        context = retriever.retrieve(retriever.plan("王奶奶偏好什么？", as_of="2026-08-24"))
        self.assertEqual(context["trends"], [])
        self.assertEqual(context["events"], [])
        self.assertIsNotNone(context["profile"])

    def test_llm_router_passes_thinking_flag(self):
        client = FakeClient(self._valid())
        router = LLMRetrievalRouter(client, thinking=True)
        router.route("王奶奶为什么活动下降？", as_of="2026-08-24", residents=self.residents)
        self.assertTrue(client.kwargs["thinking"])


if __name__ == "__main__":
    unittest.main()
