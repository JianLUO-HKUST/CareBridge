import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import PROFILES, RESIDENT_CHEN, RESIDENT_WANG
from carememory.mention_resolver import match_display_names, resolve_mentions_local


class MentionResolverTests(unittest.TestCase):
    def test_single_name_resolves(self):
        hits = match_display_names("王奶奶未参加手工活动，午餐约吃七成。", PROFILES)
        self.assertEqual([row["resident_id"] for row in hits], [RESIDENT_WANG])
        self.assertIn("王奶奶", hits[0]["source_excerpt"])

    def test_multi_name_splits(self):
        hits = match_display_names("王奶奶未参加手工；陈奶奶下午听戏。", PROFILES)
        self.assertEqual({row["resident_id"] for row in hits}, {RESIDENT_WANG, RESIDENT_CHEN})
        wang = next(row for row in hits if row["resident_id"] == RESIDENT_WANG)
        self.assertIn("王奶奶", wang["note_slice"])
        self.assertNotIn("陈奶奶", wang["note_slice"])

    def test_legal_name_also_resolves(self):
        hits = match_display_names("王秀兰未参加手工活动。", PROFILES)
        self.assertEqual([row["resident_id"] for row in hits], [RESIDENT_WANG])
        self.assertIn("王秀兰", hits[0]["source_excerpt"])

    def test_ambiguous_pronoun_stays_unresolved(self):
        intake = {"observation_id": "obs_x", "note": "她今天没怎么吃，需要关注。", "observed_at": "2026-08-06T16:30:00+08:00"}
        hits, unresolved = resolve_mentions_local(intake, PROFILES)
        self.assertEqual(hits, [])
        self.assertEqual(unresolved[0]["reason"], "no_roster_name_in_note")


if __name__ == "__main__":
    unittest.main()
