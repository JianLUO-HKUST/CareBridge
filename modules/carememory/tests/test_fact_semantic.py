"""Tests for similarity recall, window validation, and portrait projection."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.embeddings import EmbeddingIndex, event_embed_text
from carememory.fact_cluster import (
    reinforce_fact_with_events,
    validate_fact_against_window,
    window_dates_eligible,
)
from carememory.fact_retrieve import build_event_fact_index, retrieve_for_window
from carememory.portrait import build_portrait, portrait_preference_texts


def _event(day: str, *, predicate: str, value: str, memory_id: str, resident_id: str = "r_wang") -> dict:
    return {
        "memory_id": memory_id,
        "resident_id": resident_id,
        "kind": "event",
        "category": "activity",
        "predicate": predicate,
        "value": value,
        "occurred_at": f"{day}T16:30:00+08:00",
        "source_observation_ids": [f"obs_{memory_id}"],
        "source_excerpt": f"{predicate}{value}",
        "status": "validated",
        "confidence": 0.9,
        "importance": 0.6,
    }


class EmbeddingRecallTests(unittest.TestCase):
    def test_near_synonym_events_retrieve_each_other(self):
        e1 = _event("2026-08-01", predicate="参加手工活动", value="参加", memory_id="e1")
        e2 = _event("2026-08-28", predicate="参与手工活动", value="参与", memory_id="e2")
        e3 = _event("2026-08-10", predicate="夜间翻身记录完整", value="完整", memory_id="e3")
        index = build_event_fact_index([e1, e2, e3], [])
        hits = index.top_k(
            query_text=event_embed_text(e2),
            resident_id="r_wang",
            kind="event",
            k=5,
            min_score=0.2,
            exclude_ids={"e2"},
        )
        hit_ids = {row["item_id"] for row in hits}
        self.assertIn("e1", hit_ids)
        # Care-delivery literal should score lower than handicraft synonym when present.
        if "e3" in hit_ids:
            score_e1 = next(row["score"] for row in hits if row["item_id"] == "e1")
            score_e3 = next(row["score"] for row in hits if row["item_id"] == "e3")
            self.assertGreaterEqual(score_e1, score_e3)

    def test_retrieve_for_window_merges_near_synonyms(self):
        e1 = _event("2026-08-01", predicate="进食情况", value="正常", memory_id="e1")
        e2 = _event("2026-08-12", predicate="进食情况正常", value="正常", memory_id="e2")
        events_by_id = {"e1": e1, "e2": e2}
        index = build_event_fact_index([e1, e2], [])
        material, related = retrieve_for_window(
            index=index,
            resident_id="r_wang",
            window_events=[e2],
            events_by_id=events_by_id,
            facts=[],
            min_score=0.2,
        )
        self.assertEqual(related, [])
        ids = {row["memory_id"] for row in material}
        self.assertIn("e2", ids)
        self.assertIn("e1", ids)


class WindowValidationTests(unittest.TestCase):
    def test_window_dates_eligible(self):
        self.assertFalse(window_dates_eligible(["2026-08-01", "2026-08-02"]))
        self.assertTrue(window_dates_eligible(["2026-08-01", "2026-08-04"]))

    def test_validate_new_fact_against_window(self):
        e1 = _event("2026-08-01", predicate="参加手工活动", value="参加", memory_id="e1")
        e2 = _event("2026-08-04", predicate="参与手工活动", value="参与", memory_id="e2")
        obs = {
            "obs_e1": {"observation_id": "obs_e1", "resident_id": "r_wang"},
            "obs_e2": {"observation_id": "obs_e2", "resident_id": "r_wang"},
        }
        item = {
            "subject": "r_wang",
            "topic_key": "手工活动参与",
            "predicate": "参加手工活动",
            "value": "经常参加",
            "fact_type": "preference",
            "valid_from": "2026-08-01",
            "valid_to": None,
            "evidence_event_ids": ["e1", "e2"],
            "evidence_observation_ids": [],
            "support_count": 2,
            "confidence": 0.7,
            "relation": "new",
        }
        fact = validate_fact_against_window(
            item,
            resident_id="r_wang",
            as_of="2026-08-10",
            allowed_event_ids={"e1", "e2"},
            events_by_id={"e1": e1, "e2": e2},
            observations_by_id=obs,
            existing_facts=[],
            index=1,
        )
        self.assertIsNotNone(fact)
        assert fact is not None
        self.assertEqual(fact["topic_key"], "手工活动参与")
        self.assertEqual(fact["status"], "candidate")

    def test_metric_like_single_day_rejected(self):
        e1 = _event("2026-08-01", predicate="完成短距离散步", value="3650步", memory_id="e1")
        item = {
            "subject": "r_wang",
            "topic_key": "散步步数",
            "predicate": "完成短距离散步",
            "value": "3650步",
            "fact_type": "preference",
            "valid_from": "2026-08-01",
            "valid_to": None,
            "evidence_event_ids": ["e1"],
            "evidence_observation_ids": [],
            "support_count": 1,
            "confidence": 0.9,
            "relation": "new",
        }
        fact = validate_fact_against_window(
            item,
            resident_id="r_wang",
            as_of="2026-08-10",
            allowed_event_ids={"e1"},
            events_by_id={"e1": e1},
            observations_by_id={"obs_e1": {"observation_id": "obs_e1", "resident_id": "r_wang"}},
            existing_facts=[],
            index=1,
        )
        self.assertIsNone(fact)

    def test_reinforce_merges_evidence(self):
        fact = {
            "memory_id": "f1",
            "evidence_event_ids": ["e1"],
            "evidence_observation_ids": ["obs_e1"],
            "support_count": 1,
            "confidence": 0.7,
        }
        e2 = _event("2026-08-10", predicate="参与手工活动", value="参与", memory_id="e2")
        reinforce_fact_with_events(fact, [e2])
        self.assertIn("e2", fact["evidence_event_ids"])
        self.assertEqual(fact["relation"], "reinforces")


class PortraitProjectionTests(unittest.TestCase):
    def test_confirmed_fact_appears_in_preferences(self):
        profile = {
            "resident_id": "r_wang",
            "preferences": ["听戏曲"],
            "usual": {"eating": "三餐规律"},
        }
        facts = [
            {
                "memory_id": "fact_hand",
                "resident_id": "r_wang",
                "topic_key": "手工活动参与",
                "predicate": "参加手工活动",
                "value": "经常参加",
                "fact_type": "preference",
                "status": "confirmed",
                "valid_from": "2026-08-01",
                "valid_to": None,
            },
            {
                "memory_id": "fact_cand",
                "resident_id": "r_wang",
                "topic_key": "社交",
                "predicate": "喜欢聊天",
                "value": "是",
                "fact_type": "preference",
                "status": "candidate",
                "valid_from": "2026-08-01",
                "valid_to": None,
            },
        ]
        portrait = build_portrait(profile, facts, as_of="2026-08-30")
        texts = portrait_preference_texts(portrait)
        self.assertTrue(any("听戏曲" in t for t in texts))
        self.assertTrue(any("手工" in t for t in texts))
        self.assertFalse(any("聊天" in t for t in texts))
        fact_rows = [row for row in portrait["preferences"] if row.get("source") == "fact"]
        self.assertEqual(fact_rows[0]["fact_id"], "fact_hand")

    def test_suppressed_seed_preferences_are_dropped(self):
        profile = {"resident_id": "r_wang", "preferences": ["喜欢听戏曲", "喜欢晒太阳"]}
        portrait = build_portrait(profile, [], as_of="2026-08-30", suppressed_topics={"喜欢听戏曲"})
        self.assertEqual(portrait_preference_texts(portrait), ["喜欢晒太阳"])

    def test_baseline_projects_into_usual(self):
        profile = {"resident_id": "r_wang", "preferences": [], "usual": {"eating": "一般"}}
        facts = [
            {
                "memory_id": "fact_eat",
                "resident_id": "r_wang",
                "topic_key": "进食",
                "predicate": "进食",
                "value": "一向正常",
                "fact_type": "baseline_context",
                "status": "confirmed",
                "valid_from": "2026-08-01",
                "valid_to": None,
            }
        ]
        portrait = build_portrait(profile, facts, as_of="2026-08-30")
        texts = [row["text"] for row in portrait["usual"].values()]
        self.assertTrue(any("一向正常" in t for t in texts))


if __name__ == "__main__":
    unittest.main()
