import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.fact_cluster import (
    MIN_SPAN_DAYS,
    absorb_cluster,
    active_fact_for_slot,
    add_event_to_cluster,
    apply_supersede,
    empty_cluster,
    evidence_cluster_key,
    facts_valid_as_of,
    is_cluster_eligible,
    local_reinforce,
    make_cluster_id,
    mark_contested,
    validate_fact_against_cluster,
)


def _event(day: str, *, value: str = "是", predicate: str = "喜欢手工", memory_id: str | None = None) -> dict:
    token = day.replace("-", "")
    return {
        "memory_id": memory_id or f"event_r_wang_{token}_01",
        "resident_id": "r_wang",
        "kind": "event",
        "category": "activity",
        "predicate": predicate,
        "value": value,
        "occurred_at": f"{day}T16:30:00+08:00",
        "source_observation_ids": [f"obs_r_wang_{token}"],
        "source_excerpt": "参加手工",
        "status": "validated",
    }


class FactClusterTests(unittest.TestCase):
    def test_gate_requires_span_of_three_days(self):
        key = evidence_cluster_key(_event("2026-08-01"))
        cluster = empty_cluster(key, predicate="喜欢手工", value="是")
        add_event_to_cluster(cluster, _event("2026-08-01"))
        add_event_to_cluster(cluster, _event("2026-08-02", memory_id="event_r_wang_20260802_01"))
        self.assertFalse(is_cluster_eligible(cluster))
        add_event_to_cluster(cluster, _event("2026-08-04", memory_id="event_r_wang_20260804_01"))
        self.assertEqual(MIN_SPAN_DAYS, 3)
        self.assertTrue(is_cluster_eligible(cluster))

    def test_local_reinforce_merges_evidence_without_new_fact(self):
        key = evidence_cluster_key(_event("2026-08-01"))
        cluster = empty_cluster(key, predicate="喜欢手工", value="是")
        e1, e2 = _event("2026-08-01"), _event("2026-08-04", memory_id="event_r_wang_20260804_01")
        add_event_to_cluster(cluster, e1)
        add_event_to_cluster(cluster, e2)
        fact = {
            "memory_id": "fact_1",
            "resident_id": "r_wang",
            "predicate": "喜欢手工",
            "value": "是",
            "status": "candidate",
            "evidence_event_ids": [e1["memory_id"]],
            "evidence_observation_ids": list(e1["source_observation_ids"]),
            "support_count": 1,
            "confidence": 0.7,
            "cluster_id": cluster["cluster_id"],
        }
        e3 = _event("2026-08-10", memory_id="event_r_wang_20260810_01")
        add_event_to_cluster(cluster, e3)
        local_reinforce(fact, cluster, e3)
        self.assertIn(e3["memory_id"], fact["evidence_event_ids"])
        self.assertEqual(fact["relation"], "reinforces")
        self.assertEqual(fact["status"], "candidate")

    def test_absorb_and_conflict_and_supersede(self):
        key_a = evidence_cluster_key(_event("2026-08-01", value="是"))
        key_b = evidence_cluster_key(_event("2026-08-20", value="否"))
        cluster_a = empty_cluster(key_a, predicate="喜欢手工", value="是")
        cluster_b = empty_cluster(key_b, predicate="喜欢手工", value="否")
        self.assertNotEqual(make_cluster_id(key_a), make_cluster_id(key_b))
        add_event_to_cluster(cluster_a, _event("2026-08-01", value="是"))
        add_event_to_cluster(cluster_b, _event("2026-08-20", value="否", memory_id="event_r_wang_20260820_01"))
        old = {
            "memory_id": "fact_old",
            "resident_id": "r_wang",
            "predicate": "喜欢手工",
            "value": "是",
            "status": "confirmed",
            "valid_from": "2026-08-01",
            "valid_to": None,
            "evidence_event_ids": ["event_r_wang_20260801_01"],
            "cluster_id": cluster_a["cluster_id"],
        }
        new = {
            "memory_id": "fact_new",
            "resident_id": "r_wang",
            "predicate": "喜欢手工",
            "value": "否",
            "status": "candidate",
            "valid_from": "2026-08-20",
            "valid_to": None,
            "evidence_event_ids": ["event_r_wang_20260820_01"],
            "cluster_id": cluster_b["cluster_id"],
        }
        mark_contested(old, cluster_a, cluster_b, new)
        self.assertEqual(old["status"], "contested")
        self.assertEqual(new["relation"], "contradicts")
        apply_supersede(old, new, cluster_a, cluster_b, valid_to="2026-08-20")
        self.assertEqual(old["status"], "superseded")
        self.assertEqual(old["valid_to"], "2026-08-20")
        self.assertEqual(new["status"], "confirmed")
        self.assertEqual(cluster_a["role"], "historical")
        self.assertEqual(cluster_b["role"], "current")
        valid = facts_valid_as_of([old, new], resident_id="r_wang", as_of="2026-08-25", statuses={"confirmed", "superseded"})
        self.assertEqual([row["memory_id"] for row in valid], ["fact_new"])
        valid_old = facts_valid_as_of([old, new], resident_id="r_wang", as_of="2026-08-15", statuses={"confirmed", "superseded"})
        self.assertEqual([row["memory_id"] for row in valid_old], ["fact_old"])

        # absorb path: LLM 认定异键簇其实同义时，次簇并入主簇并留档
        secondary = empty_cluster(evidence_cluster_key(_event("2026-08-12", value="喜欢", memory_id="x")), predicate="喜欢手工", value="喜欢")
        add_event_to_cluster(secondary, _event("2026-08-12", value="喜欢", memory_id="event_r_wang_20260812_01"))
        self.assertNotEqual(cluster_a["cluster_id"], secondary["cluster_id"])
        absorb_cluster(cluster_a, secondary, [old])
        self.assertEqual(secondary["status"], "absorbed")
        self.assertEqual(secondary["absorbed_into"], cluster_a["cluster_id"])
        self.assertIn("event_r_wang_20260812_01", cluster_a["event_ids"])

    def test_validate_fact_must_use_cluster_events(self):
        e1 = _event("2026-08-01")
        e2 = _event("2026-08-04", memory_id="event_r_wang_20260804_01")
        key = evidence_cluster_key(e1)
        cluster = empty_cluster(key, predicate="喜欢手工", value="是")
        add_event_to_cluster(cluster, e1)
        add_event_to_cluster(cluster, e2)
        events = {e1["memory_id"]: e1, e2["memory_id"]: e2}
        observations = {
            "obs_r_wang_20260801": {"observation_id": "obs_r_wang_20260801", "resident_id": "r_wang"},
            "obs_r_wang_20260804": {"observation_id": "obs_r_wang_20260804", "resident_id": "r_wang"},
        }
        item = {
            "subject": "r_wang",
            "predicate": "喜欢手工",
            "value": "是",
            "fact_type": "preference",
            "valid_from": "2026-08-01",
            "valid_to": None,
            "evidence_event_ids": [e1["memory_id"], e2["memory_id"]],
            "evidence_observation_ids": ["obs_r_wang_20260801", "obs_r_wang_20260804"],
            "support_count": 2,
            "confidence": 0.8,
            "relation": "new",
        }
        self.assertIsNotNone(validate_fact_against_cluster(item, resident_id="r_wang", as_of="2026-08-04", cluster=cluster, events_by_id=events, observations_by_id=observations, index=1))
        item["value"] = "否"
        self.assertIsNone(validate_fact_against_cluster(item, resident_id="r_wang", as_of="2026-08-04", cluster=cluster, events_by_id=events, observations_by_id=observations, index=1))

    def test_active_fact_for_slot_ignores_closed(self):
        facts = [
            {"memory_id": "a", "resident_id": "r_wang", "predicate": "喜欢手工", "status": "superseded", "valid_to": "2026-08-20"},
            {"memory_id": "b", "resident_id": "r_wang", "predicate": "喜欢手工", "status": "confirmed", "valid_to": None},
        ]
        self.assertEqual(active_fact_for_slot(facts, "r_wang", "喜欢手工")["memory_id"], "b")


if __name__ == "__main__":
    unittest.main()
