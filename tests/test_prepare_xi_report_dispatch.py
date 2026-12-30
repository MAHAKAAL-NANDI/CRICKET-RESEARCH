"""Official XI arrival must edit the pre-kickoff report, even if XI verification is late."""
import unittest
from datetime import datetime, timezone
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
    def test_after_kickoff_does_not_send_new_alert_without_prior_receipt(self, _):
        dispatch, updated, reason = prepare(data_with(), now=NOW_AFTER)
        self.assertFalse(dispatch)
        self.assertNotIn("xi_report_dispatch", updated)
        self.assertIn("refusing to send a new alert", reason)

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_after_kickoff_recognizes_legacy_squad_preview_receipt(self, _):
        data = data_with({"squad_preview_delivery": receipt()})
        dispatch, updated, reason = prepare(data, now=NOW_AFTER)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["status"], "in_place_refresh_requested")

    @patch("scripts.prepare_xi_report_dispatch.validate_official_xi", return_value=(True, "verified"))
    def test_wrong_fixture_receipt_cannot_authorize_post_kickoff_send(self, _):
        data = data_with({"image_delivery": receipt(key="Other A|Other B|2026-12-30")})
        dispatch, _, reason = prepare(data, now=NOW_AFTER)
        self.assertFalse(dispatch)
        self.assertIn("no valid pre-kickoff Telegram report", reason)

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


if __name__ == "__main__":
    unittest.main()
