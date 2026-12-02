import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import PROFILES, RESIDENT_CHEN, RESIDENT_LI, RESIDENT_WANG, generate_observations
from carememory.ids import intake_biz_id
from carememory.mention_resolver import bind_resident, match_display_names, resolve_mentions_local
from carememory.pipeline import RuleBasedEventExtractor, build_daily_states, build_follow_ups, build_reflective_memories, extract_events_from_intakes


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.observations = generate_observations()
        cls.events, cls.unresolved = extract_events_from_intakes(cls.observations, PROFILES)
        cls.states = build_daily_states(cls.observations, PROFILES, cls.events)
        cls.trends = build_reflective_memories(cls.states, cls.events)

    def test_event_evidence_points_to_raw_observation(self) -> None:
        event = next(item for item in self.events if item["predicate"] == "care_record_incomplete")
        li_obs = next(item for item in self.observations if item["observation_id"] == intake_biz_id("li", "20260812"))
        self.assertEqual(event["source_observation_ids"], [li_obs["observation_id"]])

    def test_daily_states_are_signal_ledgers_not_indices(self) -> None:
        self.assertTrue(self.states)
        sample = self.states[0]
        self.assertIn("signals", sample)
        self.assertTrue(str(sample.get("summary_text") or "").strip())
        self.assertNotIn("personal_index", json.dumps(sample))
        wang_down = next(
            state
            for state in self.states
            if state["resident_id"] == RESIDENT_WANG and state["date"] == "2026-08-22"
        )
        dimensions = {row["dimension"] for row in wang_down["signals"]}
        self.assertIn("activity", dimensions)

    def test_reflective_memories_link_states_and_events(self) -> None:
        wang_trend = next(item for item in self.trends if item["resident_id"] == RESIDENT_WANG)
        self.assertEqual(wang_trend["kind"], "trend")
        self.assertGreater(len(wang_trend["evidence_state_ids"]), 3)
        self.assertGreater(len(wang_trend["evidence_memory_ids"]), 1)

    def test_follow_up_distinguishes_record_gap_from_health_claim(self) -> None:
        follow_ups = build_follow_ups(self.events, self.trends)
        li_task = next(item for item in follow_ups if item["resident_id"] == RESIDENT_LI)
        self.assertIn("记录完整性", li_task["title"])
        self.assertIn("不得将记录缺失", li_task["suggested_action"])

    def test_unresolved_note_is_not_written_to_a_resident(self) -> None:
        self.assertTrue(any(row.get("observation_id") == intake_biz_id("unresolved", "20260806") for row in self.unresolved))
        self.assertFalse(any(intake_biz_id("unresolved", "20260806") in event.get("source_observation_ids", []) for event in self.events))

    def test_multi_person_note_splits(self) -> None:
        mentions = match_display_names(
            "交班：王奶奶上午散步并参加手工，进食正常；陈奶奶下午听戏并与熟悉住户聊天。",
            PROFILES,
        )
        self.assertEqual({row["resident_id"] for row in mentions}, {RESIDENT_WANG, RESIDENT_CHEN})
        handoff = next(row for row in self.observations if row["observation_id"] == intake_biz_id("handoff", "20260805"))
        bound_events = []
        for mention in resolve_mentions_local(handoff, PROFILES)[0]:
            bound_events.extend(RuleBasedEventExtractor().extract(bind_resident(handoff, mention)))
        self.assertTrue({event["resident_id"] for event in bound_events} <= {RESIDENT_WANG, RESIDENT_CHEN})

    def test_rule_comparison_does_not_import_sqlite_store(self) -> None:
        source = (PROJECT_ROOT / "src" / "carememory" / "pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn("MemoryStore", source)
        self.assertNotIn("carememory.store", source)

    def test_llm_pipeline_keeps_fact_and_trend_cluster_constructors_apart(self) -> None:
        from carememory.llm_pipeline import empty_fact_cluster, empty_trend_cluster

        fact = empty_fact_cluster(
            ("r_wang", "preference", "喜欢手工", "是"),
            predicate="喜欢手工",
            value="是",
        )
        trend = empty_trend_cluster(("r_wang", "activity", "down"))
        self.assertEqual(fact["predicate"], "喜欢手工")
        self.assertEqual(trend["dimension"], "activity")


if __name__ == "__main__":
    unittest.main()
