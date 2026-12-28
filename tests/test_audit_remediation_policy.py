"""Regression checks for the locked Google-only and verified-role baseline."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# build_report imports sibling scripts as top-level modules; make that directory
# available when unittest discovery imports this test from the tests directory.
sys.path.insert(0, str(ROOT / "scripts"))
from scripts.build_report import role_group


class AuditRemediationPolicyTests(unittest.TestCase):
    def test_role_is_unverified_when_verification_flag_is_missing(self):
        self.assertEqual(role_group("Batsman"), "Unverified")

    def test_role_is_grouped_only_when_verification_is_explicit(self):
        self.assertEqual(role_group("Batsman", verified=True), "Batsman")
        self.assertEqual(role_group("Bowler", verified=False), "Unverified")

    def test_scheduled_cricbuzz_parent_workflow_is_removed(self):
        self.assertFalse((ROOT / ".github/workflows/monitor-schedule.yml").exists())

    def test_cricbuzz_child_is_not_manually_dispatchable(self):
        workflow = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_call:", workflow)
        self.assertNotIn("workflow_dispatch:", workflow)


if __name__ == "__main__":
    unittest.main()
