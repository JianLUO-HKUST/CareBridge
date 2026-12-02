import io
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.interactive_demo import (  # noqa: E402
    ask_choice,
    build_observation,
    capture_memory_slice,
    format_diff_report,
    fork_run,
    sample_note_for,
)
from carememory.run_store import write_json, write_jsonl  # noqa: E402


class InteractiveDemoTests(unittest.TestCase):
    def test_build_observation_schema(self):
        resident = {
            "resident_id": "r_wang",
            "display_name": "王奶奶",
            "baseline": {"steps": 3900, "sleep_hours": 7.1, "meal_ratio": 0.9, "social_minutes": 60},
            "care_plan": [{"name": "记录进食与饮水"}],
        }
        obs = build_observation(resident, "上午散步后表示疲倦。", "2026-08-31")
        uuid.UUID(obs["observation_id"])
        self.assertTrue(obs["interactive"])
        self.assertNotIn("metrics", obs)
        self.assertIn("王奶奶", obs["note"])
        self.assertIn("疲倦", obs["note"])

    def test_sample_note_for(self):
        note = sample_note_for({"resident_id": "r_chen", "display_name": "陈奶奶", "preferences": ["越剧", "阅读"]})
        self.assertIn("陈奶奶", note)
        self.assertIn("越剧", note)

    def test_format_diff_report_no_change(self):
        empty = {"events": {}, "facts": {}, "trends": {}, "tasks": {}}
        text = format_diff_report(empty, empty)
        self.assertIn("本轮无新增事件", text)
        self.assertIn("本轮无变化", text)
        self.assertIn("本轮无趋势变化", text)

    def test_format_diff_report_new_event(self):
        before = {"events": {}, "facts": {}, "trends": {}, "tasks": {}}
        after = {
            "events": {
                "e1": {
                    "predicate": "表示疲倦",
                    "value": "是",
                    "category": "activity",
                    "importance": 0.75,
                    "confidence": 0.9,
                    "source_excerpt": "表示疲倦",
                }
            },
            "facts": {},
            "trends": {},
            "tasks": {},
        }
        text = format_diff_report(before, after)
        self.assertIn("表示疲倦", text)
        self.assertIn("关注度 0.75", text)

    def test_ask_choice(self):
        stdin = io.StringIO("9\n1\n")
        out = io.StringIO()
        choice = ask_choice("选：", {"1": "甲", "2": "乙"}, stdin=stdin, out=out)
        self.assertEqual(choice, "1")
        self.assertIn("输入无效", out.getvalue())

    def test_fork_and_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "base"
            derived = root / "derived"
            base.mkdir()
            write_jsonl(base / "llm_events.jsonl", [{"memory_id": "e1", "resident_id": "r_wang"}])
            write_jsonl(base / "llm_facts.jsonl", [])
            write_jsonl(base / "llm_fact_clusters.jsonl", [])
            write_jsonl(base / "llm_trends.jsonl", [])
            write_json(base / "llm_follow_ups.json", [])
            write_jsonl(base / "daily_states.jsonl", [])
            write_json(base / "run_manifest.json", {"run_id": "base", "status": "success", "stages": {}})
            run_dir = fork_run(base, derived)
            self.assertTrue(run_dir.name.startswith("interactive_"))
            self.assertTrue((run_dir / "interactive_observations.jsonl").exists())
            slice_data = capture_memory_slice(run_dir, "r_wang")
            self.assertIn("e1", slice_data["events"])

    def test_resolve_base_run_prefers_llm_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rule_only = root / "08020037"
            with_events = root / "08022254"
            rule_only.mkdir()
            with_events.mkdir()
            write_json(rule_only / "run_manifest.json", {"status": "success", "stages": {}})
            write_json(with_events / "run_manifest.json", {"status": "failed", "stages": {}})
            write_jsonl(with_events / "llm_events.jsonl", [{"memory_id": "e1"}])
            from carememory.interactive_demo import _resolve_base_run

            chosen = _resolve_base_run(root, None)
            self.assertEqual(chosen.name, "08022254")


if __name__ == "__main__":
    unittest.main()
