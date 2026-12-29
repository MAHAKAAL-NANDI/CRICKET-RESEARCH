"""Guard the verified GOOGLE IT report-first Telegram delivery policy."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TelegramDeliveryPolicyTests(unittest.TestCase):
    def test_verified_published_squad_report_can_be_sent_before_official_xi(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        gate = workflow.split("      - name: Resolve validated report delivery gate", 1)[1]
        self.assertIn('if [ "$FINAL_READY" = "true" ] && [ "$XI_CONFIRMED" = "true" ]; then', gate)
        self.assertIn('echo "ready=true" >> "$GITHUB_OUTPUT"\n            echo "stage=squad_preview"', gate)
        self.assertIn("Telegram alert is permitted now without waiting for official XIs", gate)
        self.assertIn('or (report_stage == "squad_preview" and preview_ready)', workflow)
        self.assertIn('or (report_stage == "squad_preview" and preview_ready)', workflow)
        self.assertIn('echo "stage=final_xi" >> "$GITHUB_OUTPUT"', workflow)

    def test_delivery_still_fails_closed_for_unverified_report(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn("Refusing Telegram delivery: the full published-squad report and all shared report sections are not verified.", workflow)
        self.assertIn("Refusing Telegram send: the selected report stage is not fully verified.", workflow)
        self.assertIn("report_stage == \"squad_preview\" and preview_ready", workflow)
        self.assertIn('report_stage == "final_xi" and final_ready and xi_confirmed', workflow)

    def test_confirmed_receipt_accepts_verified_preview_and_final_report(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        receipt = workflow.split("      - name: Record confirmed Telegram report delivery", 1)[1]
        self.assertIn('report_stage == "squad_preview" and preview_ready', receipt)
        self.assertIn('report_stage == "final_xi" and final_ready and xi_confirmed', receipt)


if __name__ == "__main__":
    unittest.main()
