import sys
import unittest
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import PROFILES, generate_observations
from carememory.ids import intake_biz_id
from carememory.deepseek import _parse_json_object
from carememory.llm_extractor import DeepSeekEventExtractor
from carememory.mention_resolver import bind_resident, resolve_mentions_local


class FakeClient:
    def complete_json(self, messages, *, max_tokens=None, model=None):
        request = json.loads(messages[-1]["content"])
        return {"events": [
            {"category": "activity", "predicate": "reported_fatigue", "value": "true", "occurred_at": request["observed_at"], "source_observation_id": request["observation_id"], "source_excerpt": request["note"], "importance": 0.75, "confidence": 0.9},
            {"category": "health", "predicate": "diagnosis", "value": "x", "occurred_at": request["observed_at"], "source_observation_id": request["observation_id"], "source_excerpt": request["note"], "importance": 1, "confidence": 1},
        ]}


class FakeClientWrongTime:
    def complete_json(self, messages, *, max_tokens=None, model=None):
        request = json.loads(messages[-1]["content"])
        return {"events": [
            {
                "category": "activity",
                "predicate": "完成短距离散步",
                "value": "完成",
                "occurred_at": "2026-08-31T10:00:00+08:00",
                "source_observation_id": request["observation_id"],
                "source_excerpt": request["note"][:10],
                "importance": 0.6,
                "confidence": 0.9,
            },
        ]}


class DeepSeekExtractorTests(unittest.TestCase):
    def test_json_parser_accepts_accidental_markdown_fence(self):
        self.assertEqual(_parse_json_object("```json\n{\"events\": []}\n```"), {"events": []})

    def test_accepts_only_evidence_grounded_events(self):
        obs_id = intake_biz_id("wang", "20260822")
        raw = next(row for row in generate_observations() if row["observation_id"] == obs_id)
        mention = resolve_mentions_local(raw, PROFILES)[0][0]
        observation = bind_resident(raw, mention)
        events = DeepSeekEventExtractor(FakeClient()).extract(observation)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["source_observation_ids"], [obs_id])
        self.assertEqual(events[0]["predicate"], "reported_fatigue")

    def test_coerces_invented_occurred_at_to_observation_clock(self):
        observation = {
            "resident_id": "r_wang",
            "observation_id": "obs_r_wang_20260831",
            "observed_at": "2026-08-31T16:30:00+08:00",
            "note": "上午完成短距离散步，途中曾表示有点疲倦。",
        }
        events = DeepSeekEventExtractor(FakeClientWrongTime()).extract(observation)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["occurred_at"], observation["observed_at"])
        self.assertEqual(events[0]["predicate"], "完成短距离散步")


if __name__ == "__main__":
    unittest.main()
