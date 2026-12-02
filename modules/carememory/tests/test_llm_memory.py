import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import generate_observations
from carememory.llm_memory import validate_fact, validate_follow_up, validate_trend


class MemoryValidationTests(unittest.TestCase):
    def setUp(self):
        observations = generate_observations()
        self.observation_map = {row["observation_id"]: row for row in observations}
        self.events = {"e1": {"memory_id": "e1", "resident_id": "r_wang", "occurred_at": "2026-08-01T16:30:00+08:00"}, "e2": {"memory_id": "e2", "resident_id": "r_wang", "occurred_at": "2026-08-02T16:30:00+08:00"}}

    def test_fact_requires_two_different_dates(self):
        item = {"subject": "r_wang", "predicate": "prefers_handicraft", "value": "true", "fact_type": "preference", "valid_from": "2026-08-01", "valid_to": None, "evidence_event_ids": ["e1", "e2"], "evidence_observation_ids": ["obs_r_wang_20260801", "obs_r_wang_20260802"], "support_count": 2, "confidence": 0.9, "relation": "new"}
        self.assertIsNotNone(validate_fact(item, "r_wang", "2026-08-02", self.events, self.observation_map, 1))
        item["evidence_event_ids"] = ["e1", "e1"]
        self.assertIsNone(validate_fact(item, "r_wang", "2026-08-02", self.events, self.observation_map, 1))

    def test_trend_rejects_future_evidence(self):
        states = {
            "s1": {"state_id": "s1", "resident_id": "r_wang", "date": "2026-08-03", "event_ids": ["e2"]},
            "s0": {"state_id": "s0", "resident_id": "r_wang", "date": "2026-08-01", "event_ids": ["e1"]},
        }
        item = {"dimension": "activity", "direction": "down", "window_start": "2026-08-01", "window_end": "2026-08-03", "severity": "medium", "status": "active", "explanation": "activity changed", "evidence_event_ids": ["e2"], "evidence_state_ids": ["s0", "s1"], "confidence": 0.8}
        self.assertIsNone(validate_trend(item, "r_wang", "2026-08-02", states, self.events, 1))

    def test_trend_requires_two_state_days(self):
        states = {"s1": {"state_id": "s1", "resident_id": "r_wang", "date": "2026-08-01", "event_ids": ["e1"]}}
        item = {"dimension": "activity", "direction": "down", "window_start": "2026-08-01", "window_end": "2026-08-01", "severity": "medium", "status": "active", "explanation": "only one day", "evidence_event_ids": ["e1"], "evidence_state_ids": ["s1"], "confidence": 0.8}
        self.assertIsNone(validate_trend(item, "r_wang", "2026-08-01", states, self.events, 1))

    def test_care_delivery_trend_cannot_claim_missed_care(self):
        states = {
            "s1": {"state_id": "s1", "resident_id": "r_li", "date": "2026-08-12", "event_ids": ["e1"]},
            "s2": {"state_id": "s2", "resident_id": "r_li", "date": "2026-08-13", "event_ids": ["e2"]},
        }
        events = {
            "e1": {"memory_id": "e1", "resident_id": "r_li", "occurred_at": "2026-08-12T16:30:00+08:00"},
            "e2": {"memory_id": "e2", "resident_id": "r_li", "occurred_at": "2026-08-13T16:30:00+08:00"},
        }
        item = {"dimension": "care_delivery", "direction": "down", "window_start": "2026-08-12", "window_end": "2026-08-13", "severity": "medium", "status": "active", "explanation": "照护未执行", "evidence_event_ids": ["e1", "e2"], "evidence_state_ids": ["s1", "s2"], "confidence": 0.8}
        self.assertIsNone(validate_trend(item, "r_li", "2026-08-13", states, events, 1))
        triggers = {"gap": {"memory_id": "gap", "resident_id": "r_li", "predicate": "care_record_incomplete"}}
        item = {"title": "核实记录完整性", "priority": "medium", "question_to_confirm": "是否补齐记录", "suggested_action": "核实记录", "due_date": "2026-08-13", "trigger_memory_ids": ["gap"]}
        self.assertIsNotNone(validate_follow_up(item, "r_li", "2026-08-12", triggers, 1))
        item["suggested_action"] = "照护未执行"
        self.assertIsNone(validate_follow_up(item, "r_li", "2026-08-12", triggers, 1))


if __name__ == "__main__":
    unittest.main()
