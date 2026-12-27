import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from telegram_delivery_safety import (
    has_valid_message_id,
    make_pending_receipt,
    unresolved_send_for_fixture,
)


class TelegramDeliverySafetyTests(unittest.TestCase):
    def test_pending_receipt_blocks_automatic_retry_for_same_fixture(self):
        receipt = {"target_match_key": "A|B|2026-12-26", "status": "send_pending"}
        self.assertTrue(unresolved_send_for_fixture(receipt, "A|B|2026-12-26"))
        self.assertFalse(unresolved_send_for_fixture(receipt, "A|C|2026-12-26"))

    def test_confirmed_receipt_is_not_an_unresolved_send(self):
        receipt = {
            "target_match_key": "A|B|2026-12-26",
            "status": "telegram_confirmed",
            "telegram_message_id": 123,
        }
        self.assertTrue(has_valid_message_id(receipt))
        self.assertFalse(unresolved_send_for_fixture(receipt, "A|B|2026-12-26"))

    def test_pending_receipt_preserves_first_send_time_for_same_fixture(self):
        previous = {
            "target_match_key": "A|B|2026-12-26",
            "first_sent_at": "2026-12-26T01:00:00+00:00",
            "sent_at": "2026-12-26T01:05:00+00:00",
        }
        pending = make_pending_receipt(
            previous, "A|B|2026-12-26", "squad_preview", "payload", "data", "run-1",
            "2026-12-26T01:10:00+00:00",
        )
        self.assertEqual(pending["first_sent_at"], "2026-12-26T01:00:00+00:00")
        self.assertEqual(pending["status"], "send_pending")
        self.assertIsNone(pending["telegram_message_id"])

    def test_pending_receipt_does_not_inherit_first_send_time_from_old_fixture(self):
        previous = {
            "target_match_key": "Old A|Old B|2026-12-25",
            "first_sent_at": "2026-12-25T01:00:00+00:00",
            "sent_at": "2026-12-25T01:05:00+00:00",
        }
        pending = make_pending_receipt(
            previous, "A|B|2026-12-26", "squad_preview", "payload", "data", "run-2",
            "2026-12-26T01:10:00+00:00",
        )
        self.assertEqual(pending["first_sent_at"], "2026-12-26T01:10:00+00:00")

    def test_workflow_persists_pending_intent_before_first_send(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        pending = workflow.index("name: Persist Telegram send intent before first-time send")
        send = workflow.index("name: Send exact-format report image to Telegram")
        self.assertLess(pending, send)
        send_block = workflow[send:workflow.index("name: Record confirmed Telegram report delivery", send)]
        self.assertIn("steps.pending_send.outputs.ready == 'true'", send_block)
        self.assertIn("steps.delivery.outputs.edit == 'true'", send_block)

    def test_workflow_blocks_telegram_for_unconfirmed_squad_preview(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        delivery = workflow[workflow.index("name: Check if this match report has already been delivered"):
                           workflow.index("name: Build A3 landscape Excel report")]
        self.assertIn('if expected_stage == "squad_preview":', delivery)
        self.assertIn("should_send = False", delivery)
        self.assertIn("squad preview is internal-only", delivery)
        telegram = workflow[workflow.index("name: Send exact-format report image to Telegram"):
                            workflow.index("name: Record confirmed Telegram report delivery")]
        self.assertIn("Refusing Telegram send: unconfirmed official XI previews are internal-only.", telegram)

    def test_research_only_branch_call_is_dry_run_and_uses_its_ref(self):
        workflow = (ROOT / ".github/workflows/research-only.yml").read_text(encoding="utf-8")
        self.assertIn("source_ref: ${{ github.ref_name }}", workflow)
        self.assertIn("dry_run: ${{ github.ref_name != 'main' }}", workflow)
        self.assertIn("cancel-in-progress: ${{ github.ref_name != 'main' }}", workflow)

    def test_workflow_blocks_unresolved_pending_receipt(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn("unresolved_send_for_fixture(existing, key)", workflow)
        self.assertIn("Automatic resend is blocked to prevent duplicate alerts.", workflow)


if __name__ == "__main__":
    unittest.main()
