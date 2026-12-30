import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from telegram_delivery_safety import (
    has_valid_message_id,
    is_unchanged_edit_response,
    make_pending_receipt,
    unresolved_send_for_fixture,
)


class TelegramDeliverySafetyTests(unittest.TestCase):
    def test_unchanged_telegram_edit_is_successful_noop(self):
        body = '{"ok":false,"error_code":400,"description":"Bad Request: message is not modified: specified new message content and reply markup are exactly the same as a current content and reply markup of the message"}'
        self.assertTrue(is_unchanged_edit_response(400, body, True))
        self.assertFalse(is_unchanged_edit_response(400, body, False))
        self.assertFalse(is_unchanged_edit_response(401, body, True))
        self.assertFalse(is_unchanged_edit_response(400, '{"description":"other error"}', True))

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

    def test_workflow_records_confirmed_noop_edits_and_prevents_stage_regression(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        receipt = workflow[workflow.index("name: Record confirmed Telegram report delivery"):]
        self.assertNotIn("steps.telegram.outputs.message_not_modified != 'true'", receipt.split("env:", 1)[0])
        self.assertIn('stage_regression_blocked = existing_page and existing.get("report_stage") == "final_xi" and expected_stage == "squad_preview"', workflow)
        self.assertIn("and not stage_regression_blocked", workflow)

    def test_workflow_revision_hash_includes_renderer_dependencies(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn('"renderer_dependencies_sha256"', workflow)
        self.assertIn('live_display = (data.get("live_state") or {}).get("live_display") or {}', workflow)
        for field in ("current_batters", "next_expected_batter", "current_bowler", "next_expected_bowler"):
            self.assertIn(f'"{field}"', workflow)
        for dependency in (
            "scripts/report_player_selection.py",
            "scripts/report_spec.py",
            "scripts/fixture_time.py",
            "scripts/research_record_utils.py",
            "scripts/cricket_metrics.py",
            "scripts/venue_names.py",
            "scripts/live_match_display.py",
            "scripts/player_name_aliases.py",
        ):
            self.assertIn(dependency, workflow)

    def test_report_builder_does_not_cancel_active_run(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn("cancel-in-progress: false", workflow)

    def test_workflow_blocks_unresolved_pending_receipt(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn("unresolved_send_for_fixture(image_receipt, key)", workflow)
        self.assertIn("Automatic resend is blocked to prevent duplicate alerts.", workflow)


if __name__ == "__main__":
    unittest.main()
