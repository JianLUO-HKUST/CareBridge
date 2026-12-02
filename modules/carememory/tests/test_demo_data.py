import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import DAYS, PROFILES, generate_observations, write_demo_data
from carememory.ids import intake_biz_id


class DemoDataTests(unittest.TestCase):
    def test_generates_named_intakes_without_metrics(self) -> None:
        observations = generate_observations()
        self.assertEqual(len(observations), DAYS * len(PROFILES) + 2)
        self.assertEqual(len({item["observation_id"] for item in observations}), len(observations))
        sample = observations[0]
        self.assertNotIn("metrics", sample)
        self.assertNotIn("resident_id", sample)
        self.assertIn("note", sample)
        uuid.UUID(sample["observation_id"])
        self.assertTrue(any(name in sample["note"] for name in ("王奶奶", "李爷爷", "陈奶奶")))

    def test_wang_rain_day_is_explicitly_explained(self) -> None:
        rain_day = next(item for item in generate_observations() if item["observation_id"] == intake_biz_id("wang", "20260820"))
        self.assertIn("下雨", rain_day["note"])
        self.assertIn("室内轻活动", rain_day["note"])
        self.assertIn("王奶奶", rain_day["note"])

    def test_generated_labels_are_separate_from_observations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_demo_data(Path(tmp))
            observation = json.loads(paths["observations"].read_text(encoding="utf-8").splitlines()[0])
            self.assertNotIn("ground_truth", observation)
            self.assertTrue(json.loads(paths["ground_truth"].read_text(encoding="utf-8"))["evaluation_only"])
            profile = json.loads(paths["profiles"].read_text(encoding="utf-8"))[0]
            self.assertIn("usual", profile)
            self.assertNotIn("baseline", profile)
            self.assertEqual(profile["full_name"], "王秀兰")
            self.assertEqual(profile["form_of_address"], "王奶奶")
            self.assertEqual(profile["birth_date"], "1944-03-12")
            self.assertNotIn("age", profile)
            uuid.UUID(profile["resident_id"])


if __name__ == "__main__":
    unittest.main()
