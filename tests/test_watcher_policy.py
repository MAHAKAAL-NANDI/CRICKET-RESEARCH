"""Regression tests for the five-minute official-XI watcher."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OfficialXIWatcherPolicyTests(unittest.TestCase):
    def test_watcher_runs_on_five_minute_schedule_and_activates_one_hour_before_kickoff(self):
        workflow = (ROOT / ".github/workflows/official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "*/5 * * * *"', workflow)
        self.assertIn("watch_start=kickoff-timedelta(hours=1)", workflow)
        self.assertIn("active=watch_start <= now", workflow)
        self.assertIn("python scripts/poll_official_xi.py --timeout-seconds 0", workflow)
        self.assertNotIn("sleep 20", workflow)
        self.assertNotIn("timeout-seconds 240", workflow)

    def test_watcher_poll_is_lightweight_and_preview_research_is_independent(self):
        workflow = (ROOT / ".github/workflows/official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertNotIn("pip install -r requirements.txt", workflow)
        self.assertIn("gh workflow run research-only.yml", workflow)
        self.assertNotIn("dry_run=true", workflow)
        self.assertIn("Telegram delivery is governed by GOOGLE IT report completeness, not XI status", workflow)
        self.assertIn("steps.verify.outputs.confirmed == 'true'", workflow)

    def test_slot_one_xi_persistence_does_not_copy_research_file_onto_itself(self):
        workflow = (ROOT / ".github/workflows/official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn('if slot == "1":', workflow)
        self.assertIn('target=Path("data/match2/research.json")', workflow)
        self.assertIn('shutil.copyfile("data/research.json",target)', workflow)
        slot_one_branch = workflow.split('if slot == "1":', 1)[1].split('else:', 1)[0]
        self.assertNotIn("shutil.copyfile", slot_one_branch)

    def test_ci_report_preview_is_skipped_for_a_completed_default_fixture(self):
        workflow = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
        self.assertIn("Check whether the default fixture is still upcoming", workflow)
        self.assertIn("parse_fixture_kickoff(match).astimezone(timezone.utc)", workflow)
        self.assertIn("FileNotFoundError", workflow)
        self.assertIn("steps.preview_gate.outputs.should_render == 'true'", workflow)
        self.assertIn("if-no-files-found: error", workflow)

    def test_manual_internal_preview_supports_both_configured_slots(self):
        workflow = (ROOT / ".github/workflows/research-only.yml").read_text(encoding="utf-8")
        self.assertIn('options:\n          - "1"\n          - "2"', workflow)
        self.assertIn("inputs.slot || '1'", workflow)
        deliver = workflow.split("  deliver:", 1)[1]
        self.assertIn("slot: ${{ matrix.slot }}", deliver)
        self.assertNotIn('slot: "1"', deliver)
        self.assertIn("nandi-cricket-research-only-v3-${{ inputs.slot || '1' }}", workflow)
        self.assertIn("cancel-in-progress: true", workflow)


if __name__ == "__main__":
    unittest.main()
