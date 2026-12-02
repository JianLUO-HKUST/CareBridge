import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import PROFILES
from carememory.pipeline import build_daily_states
from carememory.trend_cluster import (
    active_trend_for_slot,
    add_state_to_cluster,
    cluster_key,
    day_direction,
    empty_cluster,
    event_ids_for_direction,
    is_cluster_eligible,
    local_reinforce_trend,
    make_cluster_id,
    mark_improving,
)


def _event(resident_id: str, day: str, index: int, category: str, predicate: str, polarity: str) -> dict:
    return {
        "memory_id": f"event_{resident_id}_{day.replace('-', '')}_{index:02d}",
        "resident_id": resident_id,
        "kind": "event",
        "category": category,
        "predicate": predicate,
        "value": "true",
        "occurred_at": f"{day}T16:30:00+08:00",
        "source_observation_ids": [f"obs_{resident_id}_{day.replace('-', '')}"],
        "source_excerpt": predicate,
        "polarity": polarity,
        "importance": 0.7,
        "confidence": 0.9,
        "status": "active",
    }


class TrendClusterTests(unittest.TestCase):
    def test_single_day_is_not_eligible(self):
        events = [_event("r_wang", "2026-08-21", 1, "activity", "reported_fatigue", "concerning")]
        states = build_daily_states([], PROFILES, events)
        cluster = empty_cluster(cluster_key("r_wang", "activity", "down"))
        add_state_to_cluster(cluster, states[0], event_ids_for_direction(states[0], "activity", "down"))
        self.assertFalse(is_cluster_eligible(cluster))

    def test_same_direction_days_become_eligible_and_reinforce_locally(self):
        events = [
            _event("r_wang", "2026-08-21", 1, "activity", "reported_fatigue", "concerning"),
            _event("r_wang", "2026-08-22", 1, "activity", "did_not_participate", "concerning"),
            _event("r_wang", "2026-08-24", 1, "activity", "walk_shortened", "concerning"),
        ]
        states = build_daily_states([], PROFILES, events)
        key = cluster_key("r_wang", "activity", "down")
        cluster = empty_cluster(key)
        for state in states:
            add_state_to_cluster(cluster, state, event_ids_for_direction(state, "activity", "down"))
        self.assertTrue(is_cluster_eligible(cluster))
        trend = {
            "memory_id": "trend_r_wang_activity",
            "resident_id": "r_wang",
            "dimension": "activity",
            "direction": "down",
            "status": "active",
            "window_start": "2026-08-21",
            "window_end": "2026-08-22",
            "evidence_state_ids": [states[0]["state_id"], states[1]["state_id"]],
            "evidence_memory_ids": [],
            "confidence": 0.6,
        }
        local_reinforce_trend(trend, cluster, states[2])
        self.assertEqual(trend["window_end"], "2026-08-24")
        self.assertIn(states[2]["state_id"], trend["evidence_state_ids"])
        self.assertGreater(trend["confidence"], 0.6)
        self.assertEqual(active_trend_for_slot([trend], "r_wang", "activity")["memory_id"], trend["memory_id"])

    def test_opposite_day_marks_improving(self):
        trend = {
            "memory_id": "t1",
            "resident_id": "r_wang",
            "dimension": "activity",
            "direction": "down",
            "status": "active",
            "window_start": "2026-08-21",
            "window_end": "2026-08-27",
            "evidence_state_ids": ["state_r_wang_20260821"],
            "confidence": 0.7,
        }
        recovery = {
            "state_id": "state_r_wang_20260828",
            "resident_id": "r_wang",
            "date": "2026-08-28",
            "signals": [{"dimension": "activity", "polarity": "positive", "event_ids": ["e9"]}],
            "event_ids": ["e9"],
        }
        self.assertEqual(day_direction(recovery, "activity"), "positive")
        mark_improving(trend, recovery)
        self.assertEqual(trend["status"], "improving")
        self.assertEqual(trend["window_end"], "2026-08-28")

    def test_cluster_id_is_stable(self):
        self.assertEqual(make_cluster_id(cluster_key("r_wang", "activity", "down")), make_cluster_id(("r_wang", "activity", "down")))


if __name__ == "__main__":
    unittest.main()
