"""Regression tests for the five-minute official-XI watcher."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OfficialXIWatcherPolicyTests(unittest.TestCase):
    def test_google_it_handoff_is_complete_gate_only_and_second_setup_owns_delivery(self):
        first = (ROOT / ".github/workflows/research-only.yml").read_text(encoding="utf-8")
        second = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        deliver = first.split("  deliver:", 1)[1]
        self.assertIn("needs: research", deliver)
        self.assertIn("if: needs.research.result == 'success'", deliver)
        self.assertIn("handoff_package: true", deliver)
        self.assertIn("source_ref: ${{ github.ref_name }}", deliver)
        self.assertIn("handoff_package:", second)
        self.assertIn("inputs.handoff_package != true", second)
        self.assertGreaterEqual(second.count("if: inputs.handoff_package != true"), 8)
        persist = second.split("      - name: Persist refreshed research data", 1)[1].split("      - name:", 1)[0]
        self.assertIn("inputs.handoff_package != true", persist)
        for step_name in (
            "Load active fixture from data/fixture.json",
            "Bind Cricbuzz match ID when available (optional source)",
            "Mark reduced verified T20 history targets",
            "Populate full published squads (not XI)",
            "Enforce men's T20/T20I player-history format",
        ):
            block = second.split("      - name: " + step_name, 1)[1].split("      - name:", 1)[0]
            self.assertIn("if: inputs.handoff_package != true", block)
        self.assertIn("Telegram/report delivery: owned by the second setup", first)
        self.assertNotIn("run: python scripts/source_hub.py", first)

    def test_watcher_runs_on_five_minute_schedule_and_activates_one_hour_before_kickoff(self):
        workflow = (ROOT / ".github/workflows/official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "*/5 * * * *"', workflow)
        self.assertIn("watch_start=kickoff-timedelta(hours=1)", workflow)
        self.assertIn("active=watch_start <= now", workflow)
        self.assertIn("python scripts/poll_official_xi.py --timeout-seconds 0", workflow)
        self.assertNotIn("sleep 20", workflow)
        self.assertNotIn("timeout-seconds 240", workflow)

    def test_watcher_poll_is_lightweight_and_previews_are_internal(self):
        workflow = (ROOT / ".github/workflows/official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertNotIn("pip install -r requirements.txt", workflow)
        self.assertNotIn("gh workflow run research-only.yml", workflow)
        self.assertNotIn("dry_run=true", workflow)
        self.assertIn("gh workflow run build-report.yml", workflow)
        self.assertIn("steps.verify.outputs.confirmed == 'true'", workflow)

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
