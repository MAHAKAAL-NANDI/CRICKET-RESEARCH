import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LiveTelegramRefreshContractTests(unittest.TestCase):
    def test_dismissal_monitor_rebuilds_existing_report_only_after_state_change(self):
        monitor = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("snapshot_changed: ${{ steps.poll.outputs.snapshot_changed == 'true' || steps.sportmonks.outputs.snapshot_changed == 'true' }}", monitor)
        refresh = monitor[monitor.index("refresh-existing-telegram-page:"):]
        self.assertIn("needs.poll-dismissals.outputs.snapshot_changed == 'true'", refresh)
        self.assertIn("needs.poll-dismissals.outputs.xi_newly_confirmed == 'true'", refresh)
        self.assertIn("live_refresh: true", refresh)
        self.assertIn("slot: ${{ inputs.slot || '1' }}", refresh)

    def test_report_builder_edits_the_fixture_bound_existing_telegram_message(self):
        builder = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn('endpoint = "editMessageMedia"', builder)
        self.assertIn("EXISTING_MESSAGE_ID", builder)
        self.assertIn("edit_existing = existing_page and live_refresh", builder)
        self.assertIn("Refusing live refresh without the recorded Telegram message_id.", builder)
        self.assertIn("Record confirmed Telegram report delivery", builder)

    def test_live_pollers_require_verified_xi_and_do_not_send_on_unverified_squad(self):
        cricbuzz = (ROOT / "scripts/poll_cricbuzz_dismissals.py").read_text(encoding="utf-8")
        sportmonks = (ROOT / "scripts/poll_sportmonks_dismissals.py").read_text(encoding="utf-8")
        self.assertIn("validate_registered_official_xi(research)", cricbuzz)
        self.assertIn("if not xi_ready:", cricbuzz)
        self.assertIn("if not xi_confirmed:", sportmonks)
        self.assertIn("Official playing XI is not verified", sportmonks)


if __name__ == "__main__":
    unittest.main()
