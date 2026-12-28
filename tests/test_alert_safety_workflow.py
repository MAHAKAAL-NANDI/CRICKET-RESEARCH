"""Regression checks for high-risk Telegram delivery and live-update gates."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AlertSafetyWorkflowTests(unittest.TestCase):
    def test_delivery_receipt_is_persisted_before_research_refresh(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        receipt = workflow.index("- name: Record confirmed Telegram report delivery")
        persist = workflow.index("- name: Persist refreshed research data")
        self.assertLess(receipt, persist)
        self.assertIn('"first_sent_at": first_sent', workflow)
        self.assertIn('existing.get("first_sent_at") or existing.get("sent_at")', workflow)

    def test_live_dismissal_monitor_is_disabled_without_non_google_requests(self):
        monitor = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("disabled", monitor.casefold())
        self.assertNotIn("cricbuzz.com/api", monitor.casefold())
        self.assertNotIn("sportmonks", monitor.casefold())
        self.assertNotIn("live_refresh: true", monitor)

    def test_disabled_live_monitor_cannot_purge_fixtures_or_contact_telegram(self):
        workflow = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("disabled", workflow.casefold())
        self.assertNotIn("api.telegram.org", workflow)
        self.assertNotIn("Purge fixture file", workflow)
        self.assertNotIn("Commit confirmed dismissal state", workflow)

    def test_disabled_live_monitor_has_no_telegram_deletion_or_local_purge_steps(self):
        workflow = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        self.assertNotIn("Delete the public Telegram match report", workflow)
        self.assertNotIn("Purge fixture file", workflow)


if __name__ == "__main__":
    unittest.main()
