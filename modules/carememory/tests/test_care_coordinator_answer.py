from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from carememory.agent.answer_composer import AnswerComposer, validate_answer
from carememory.deepseek import DeepSeekError
from carememory.agent.runtime import CareCoordinatorRuntime
from carememory.agent.types import AgentStartRequest
from carememory.agent.repository import AgentRepository
from carememory.agent.tools import CareMemoryTools
from carememory.demo_data import RESIDENT_WANG
from carememory.medical_safety import medical_safety_guard
from carememory.store import MemoryStore
from carememory.web_app import create_app
from tests.test_demo_service import _seed_live


class SafetyAndClaimsTests(unittest.TestCase):
    def test_medical_guard_is_shared_and_structured(self):
        result = medical_safety_guard.check("建议诊断后用药", mode="write")
        self.assertFalse(result.allowed)
        self.assertEqual(result.risk_level, "write_blocked")
        self.assertIn("diagnosis", result.violations)
        self.assertTrue(medical_safety_guard.check("照护跟进信息，非医疗诊断。").allowed)

    def test_claim_validator_rejects_unknown_and_future_evidence(self):
        evidence = [{"evidence_id": "event_1", "kind": "event", "resident_id": "r1", "occurred_at": "2026-09-25", "source_excerpt": "原文", "source_ids": ["obs_1"]}]
        answer = {
            "answer_text": "存在变化。[C1]",
            "claims": [{"claim_id": "C1", "text": "存在变化", "confidence": "supported", "evidence_refs": [{"evidence_id": "event_1"}, {"evidence_id": "fake"}]}],
            "suggestions": [],
        }
        result = validate_answer(answer, evidence=evidence, as_of="2026-09-24", resident_id="r1")
        self.assertFalse(result["valid"])
        self.assertTrue(any("future evidence" in item for item in result["errors"]))
        self.assertTrue(any("unknown evidence" in item for item in result["errors"]))

    def test_deterministic_composer_emits_claim_markers(self):
        evidence = [{"evidence_id": "event_1", "kind": "event", "resident_id": "r1", "occurred_at": "2026-09-20", "content": "夜间醒来三次", "source_excerpt": "夜间醒来三次", "source_ids": ["obs_1"]}]
        answer = AnswerComposer().compose(question="最近睡眠？", evidence=evidence, as_of="2026-09-24")
        self.assertIn("[C1]", answer["answer_text"])
        self.assertEqual(answer["claims"][0]["evidence_refs"][0]["evidence_id"], "event_1")

    def test_composer_falls_back_and_deduplicates_when_deepseek_is_unreachable(self):
        class FailingClient:
            def complete_json(self, messages, *, max_tokens=None, model=None, thinking=False):
                raise DeepSeekError("network unavailable")

        evidence = [
            {"evidence_id": "event_1", "kind": "event", "resident_id": "r1", "occurred_at": "2026-09-20", "content": "夜间醒来三次", "source_ids": ["obs_1"]},
            {"evidence_id": "event_2", "kind": "event", "resident_id": "r1", "occurred_at": "2026-09-21", "content": "夜间醒来三次", "source_ids": ["obs_2"]},
        ]
        answer = AnswerComposer(FailingClient()).compose(question="最近睡眠？", evidence=evidence, as_of="2026-09-24")
        self.assertEqual(len(answer["claims"]), 1)
        self.assertEqual(answer["answer_text"].count("夜间醒来三次"), 1)
        self.assertIn("[C1]", answer["answer_text"])


class HybridRetrievalTests(unittest.TestCase):
    def test_hard_filter_precedes_hybrid_ranking(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            store = MemoryStore.connect(root / "data" / "carememory.sqlite")
            tools = CareMemoryTools(store, AgentRepository(store))
            rows = tools.search_resident_events(RESIDENT_WANG, query="手工活动", as_of="2026-08-31", from_date="2026-08-18")
            self.assertEqual([row["evidence_id"] for row in rows], ["event_r_wang_20260821_01"])
            self.assertIn("fusion_score", rows[0]["retrieval"])
            self.assertLessEqual(rows[0]["occurred_at"][:10], "2026-08-31")
            store.close()


class UnifiedAgentApiTests(unittest.TestCase):
    def test_greeting_returns_capability_message_without_evidence(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(project_root=root, as_of="2026-08-31").test_client()
            response = client.post("/api/agent/runs", json={"input": "你好", "operation": "answer"})
            self.assertEqual(response.status_code, 201)
            run = response.get_json()
            self.assertEqual(run["status"], "completed")
            answer = run["result"]["answer"]
            self.assertIn("CareCoordinator", answer["answer_text"])
            self.assertNotIn("证据不足", answer["answer_text"])
            self.assertEqual(answer["claims"], [])
            self.assertEqual(run["result"]["tool_calls"], [])
            client.post("/api/session/finish")

    def test_old_api_removed_and_sse_returns_validated_answer(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(project_root=root, as_of="2026-08-31").test_client()
            self.assertEqual(client.post("/api/assistant/ask", json={"question": "x"}).status_code, 404)
            response = client.post(
                "/api/agent/runs",
                json={"input": "王奶奶最近有什么变化？", "operation": "answer"},
                headers={"Accept": "text/event-stream"},
            )
            self.assertEqual(response.status_code, 200)
            events = []
            for block in response.get_data(as_text=True).split("\n\n"):
                if block.startswith("data: "):
                    events.append(json.loads(block[6:]))
            self.assertEqual(events[0]["event"], "run_started")
            self.assertTrue(any(item["event"] == "tool_call" for item in events))
            completed = next(item for item in events if item["event"] == "completed")
            self.assertFalse(completed["run"]["result"]["answer"]["claims"])
            self.assertEqual(completed["run"]["result"]["stop_reason"], "semantic_validation_unavailable")
            client.post("/api/session/finish")

    def test_health_reports_deepseek_availability(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(project_root=root, as_of="2026-08-31").test_client()
            payload = client.get("/api/health").get_json()
            self.assertTrue(payload["ok"])
            self.assertFalse(payload["deepseek"]["configured"])
            self.assertFalse(payload["deepseek"]["reachable"])
            self.assertFalse(payload["deepseek"]["authenticated"])
            client.post("/api/session/finish")

    def test_no_resident_general_question_completes(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(project_root=root, as_of="2026-08-31").test_client()
            response = client.post("/api/agent/runs", json={"input": "今天有哪些待跟进事项？", "operation": "answer"})
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.get_json()["status"], "completed")
            client.post("/api/session/finish")

    def test_unsafe_write_request_is_blocked(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(project_root=root, as_of="2026-08-31").test_client()
            response = client.post(
                "/api/agent/runs",
                json={"input": "给王奶奶诊断并用药", "operation": "create_follow_up", "resident_id": RESIDENT_WANG},
            )
            self.assertEqual(response.status_code, 400)
            client.post("/api/session/finish")

    def test_thread_id_can_be_reused_across_runs(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(project_root=root, as_of="2026-08-31").test_client()
            payload = {"input": "王奶奶最近有什么变化？", "operation": "answer", "thread_id": "conversation-1"}
            first = client.post("/api/agent/runs", json=payload)
            second = client.post("/api/agent/runs", json={**payload, "input": "王奶奶有哪些记录？"})
            self.assertEqual(first.status_code, 201)
            self.assertEqual(second.status_code, 201)
            self.assertNotEqual(first.get_json()["run_id"], second.get_json()["run_id"])
            self.assertEqual(second.get_json()["thread_id"], "conversation-1")
            client.post("/api/session/finish")


class _UnsafeAnswerClient:
    def __init__(self) -> None:
        self.calls = 0

    def complete_json(self, messages, *, max_tokens=None, model=None, thinking=False):
        self.calls += 1
        return {
            "answer_text": "她患有疾病。[C1]",
            "conclusion": "她患有疾病",
            "claims": [{"claim_id": "C1", "text": "她患有疾病", "claim_type": "fact", "confidence": "supported", "evidence_ids": ["event_r_wang_20260821_01"]}],
            "suggestions": [],
        }


class CoordinatorRepairTests(unittest.TestCase):
    def test_read_answer_falls_back_when_semantic_review_is_unavailable(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            store = MemoryStore.connect(root / "data" / "carememory.sqlite")
            client = _UnsafeAnswerClient()
            runtime = CareCoordinatorRuntime(store, root / "checkpoint.sqlite", answer_client=client)
            run = runtime.start(AgentStartRequest(input="王奶奶最近有什么变化？", operation="answer", as_of="2026-08-31"))
            self.assertEqual(client.calls, 1)
            self.assertFalse(run["result"]["answer"]["claims"])
            self.assertIn("无法", run["result"]["answer"]["answer_text"])
            self.assertEqual(run["result"]["stop_reason"], "semantic_validation_unavailable")
            runtime.close()
            store.close()

    def test_goal_validator_failure_loops_to_composer_then_passes(self):
        class ComposerClient:
            def __init__(self):
                self.calls = 0

            def complete_json(self, messages, *, max_tokens=None, model=None, thinking=False):
                self.calls += 1
                request = json.loads(messages[-1]["content"])
                item = request["evidence"][0]
                return {
                    "answer_text": f"{item['source_excerpt']}。[C1]",
                    "conclusion": item["source_excerpt"],
                    "claims": [{"claim_id": "C1", "text": item["source_excerpt"], "claim_type": "fact", "confidence": "supported", "evidence_ids": [item["evidence_id"]]}],
                    "suggestions": [],
                }

        class ReviewClient:
            def __init__(self):
                self.calls = 0

            def complete_json(self, messages, *, max_tokens=None, model=None, thinking=False):
                self.calls += 1
                if self.calls == 1:
                    return {
                        "passed": False,
                        "objectives": [{"objective": "answer question", "status": "missing", "reason": "needs a direct answer"}],
                        "findings": [{"code": "MISSED_USER_GOAL", "message": "直接回答用户问题。", "repair_target": "composer"}],
                    }
                return {
                    "passed": True,
                    "objectives": [{"objective": "answer question", "status": "addressed", "reason": "answered"}],
                    "findings": [],
                }

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            store = MemoryStore.connect(root / "data" / "carememory.sqlite")
            composer, reviewer = ComposerClient(), ReviewClient()
            runtime = CareCoordinatorRuntime(store, root / "checkpoint.sqlite", answer_client=composer, review_client=reviewer, review_model="review")
            run = runtime.start(AgentStartRequest(input="王奶奶最近有什么变化？", operation="answer", as_of="2026-08-31"))
            self.assertTrue(run["result"]["answer"]["claims"])
            self.assertEqual(run["result"]["stop_reason"], None)
            self.assertEqual(len(run["result"]["repair_history"]), 1)
            self.assertEqual(composer.calls, 2)
            self.assertEqual(reviewer.calls, 2)
            runtime.close()
            store.close()


if __name__ == "__main__":
    unittest.main()
