from __future__ import annotations

import unittest

from carememory.agent.policy import evaluate_action


class AgentPolicyTests(unittest.TestCase):
    def test_read_only_handoff_never_requires_approval(self):
        result = evaluate_action("handoff", {"evidence": [], "trend_ids": []})
        self.assertTrue(result["allowed"])
        self.assertFalse(result["requires_approval"])

    def test_write_requires_evidence_and_approval(self):
        blocked = evaluate_action("create_follow_up", {"evidence": [], "trend_ids": []})
        self.assertFalse(blocked["allowed"])
        allowed = evaluate_action("create_follow_up", {"evidence": [{"memory_id": "e1"}], "trend_ids": []})
        self.assertTrue(allowed["allowed"])
        self.assertTrue(allowed["requires_approval"])


if __name__ == "__main__":
    unittest.main()
