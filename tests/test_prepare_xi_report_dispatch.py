"""Official XI arrival must edit the pre-kickoff report, even if XI verification is late."""
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.prepare_xi_report_dispatch import prepare

KEY = "Team A|Team B|2026-12-30"
KICKOFF = datetime(2026, 12, 30, 21, 30, tzinfo=timezone.utc)
NOW_AFTER = datetime(2026, 12, 30, 22, 0, tzinfo=timezone.utc)
NOW_BEFORE = datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc)


def receipt(stage="squad_preview", key=KEY):
    return {
        "target_match_key": key,
        "report_stage": stage,
        "first_sent_at": "2026-12-30T19:00:00+00:00",
        "sent_at": "2026-12-30T19:00:00+00:00",
        "status": "telegram_confirmed",
        "telegram_message_id": 88,
        "payload_sha256": "a" * 64,
        "report_data_sha256": "b" * 64,
    }


def data_with(receipts=None):
    data = {
        "target_match": {
            "team_1": "Team A",
            "team_2": "Team B",
            "date": "2026-12-30",
            "time": "9:30 PM UTC",
        }
    }
    if receipts:
        data.update(receipts)
    return data


class PrepareXiReportDispatchTests(unittest.TestCase):
    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_after_kickoff_dispatches_in_place_when_preview_receipt_exists(self, _):
        data = data_with({"image_delivery": receipt()})
        dispatch, updated, reason = prepare(data, now=NOW_AFTER)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["status"], "in_place_refresh_requested")
        self.assertIn("edit the existing", reason)

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_after_kickoff_dispatches_final_xi_build_without_receipt_for_strict_gate(self, _):
        dispatch, updated, reason = prepare(data_with(), now=NOW_AFTER)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["status"], "initial_final_xi_send_requested")
        self.assertIn("strict final-XI readiness gate", reason)

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_after_kickoff_recognizes_legacy_squad_preview_receipt(self, _):
        data = data_with({"squad_preview_delivery": receipt()})
        dispatch, updated, reason = prepare(data, now=NOW_AFTER)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["status"], "in_place_refresh_requested")

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_existing_report_sent_after_kickoff_is_still_edited_in_place(self, _):
        late_receipt = receipt()
        late_receipt["first_sent_at"] = "2026-12-30T22:00:00+00:00"
        late_receipt["sent_at"] = "2026-12-30T22:00:00+00:00"
        data = data_with({"image_delivery": late_receipt})
        dispatch, updated, reason = prepare(data, now=NOW_AFTER)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["status"], "in_place_refresh_requested")
        self.assertIn("edit the existing", reason)

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_final_xi_receipt_sent_after_kickoff_still_suppresses_repeat(self, _):
        late_receipt = receipt(stage="final_xi")
        late_receipt["first_sent_at"] = "2026-12-30T22:00:00+00:00"
        late_receipt["sent_at"] = "2026-12-30T22:00:00+00:00"
        data = data_with({"image_delivery": late_receipt})
        dispatch, _, reason = prepare(data, now=NOW_AFTER)
        self.assertFalse(dispatch)
        self.assertIn("final-XI Telegram receipt already exists", reason)

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_wrong_fixture_receipt_cannot_authorize_in_place_edit(self, _):
        data = data_with({"image_delivery": receipt(key="Other A|Other B|2026-12-30")})
        dispatch, updated, reason = prepare(data, now=NOW_AFTER)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["status"], "initial_final_xi_send_requested")
        self.assertIn("strict final-XI readiness gate", reason)

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_final_xi_receipt_suppresses_repeat_dispatch(self, _):
        data = data_with({"image_delivery": receipt(stage="final_xi")})
        dispatch, _, reason = prepare(data, now=NOW_AFTER)
        self.assertFalse(dispatch)
        self.assertIn("final-XI Telegram receipt already exists", reason)

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_before_kickoff_can_dispatch_without_prior_receipt(self, _):
        dispatch, updated, _ = prepare(data_with(), now=NOW_BEFORE)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["status"], "initial_final_xi_send_requested")

    def test_report_builder_reuses_legacy_squad_preview_receipt(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn('legacy_preview_receipt = data.get("squad_preview_delivery") or {}', workflow)
        self.assertIn("should_send and not edit_existing and not existing_page", workflow)
        self.assertIn("receipt_claims_existing_page and not existing_page", workflow)
        self.assertIn("Automatic resend is blocked to prevent a duplicate alert", workflow)
        self.assertIn('previous_receipt = legacy_preview_receipt', workflow)
        self.assertNotIn("Final delivery remains XI-gated", workflow)

    def test_manual_preview_workflow_describes_immediate_published_squad_delivery(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/send-squad-preview.yml").read_text(encoding="utf-8")
        self.assertIn("may be sent immediately without waiting for official XIs", workflow)
        self.assertIn("name: Published-Squad Research and Report Refresh", workflow)
        self.assertNotIn("preview stays internal until both official XIs", workflow)


if __name__ == "__main__":
    unittest.main()
