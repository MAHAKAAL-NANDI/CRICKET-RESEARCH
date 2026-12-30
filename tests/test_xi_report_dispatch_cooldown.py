import unittest
from datetime import datetime, timedelta, timezone

from scripts.prepare_xi_report_dispatch import prepare


class FinalXIDispatchCooldownTests(unittest.TestCase):
    def valid_data(self):
        return {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-19", "time": "12:35 PM IST"},
            "official_playing_xi": {
                "status": "confirmed",
                "target_match_key": "Team A|Team B|2026-12-19",
                "source": "https://www.windiescricket.com/match/1234",
                "announced_at": "2026-12-19T03:00:00+00:00",
                "teams": {"Team A": [f"A{i}" for i in range(11)], "Team B": [f"B{i}" for i in range(11)]},
            },
        }

    def test_first_verified_xi_dispatches_and_sets_marker(self):
        now = datetime(2026, 12, 19, 4, 5, tzinfo=timezone.utc)
        dispatch, updated, _ = prepare(self.valid_data(), now)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["target_match_key"], "Team A|Team B|2026-12-19")
        self.assertEqual(updated["xi_report_dispatch"]["last_dispatched_at"], now.isoformat())

    def test_recent_dispatch_is_suppressed(self):
        now = datetime(2026, 12, 19, 4, 5, tzinfo=timezone.utc)
        data = self.valid_data()
        data["xi_report_dispatch"] = {
            "target_match_key": "Team A|Team B|2026-12-19",
            "last_dispatched_at": (now - timedelta(minutes=2)).isoformat(),
            "status": "dispatch_requested",
        }
        dispatch, updated, _ = prepare(data, now)
        self.assertFalse(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["last_dispatched_at"], (now - timedelta(minutes=2)).isoformat())

    def test_retry_after_cooldown_expiry(self):
        now = datetime(2026, 12, 19, 4, 5, tzinfo=timezone.utc)
        data = self.valid_data()
        data["xi_report_dispatch"] = {
            "target_match_key": "Team A|Team B|2026-12-19",
            "last_dispatched_at": (now - timedelta(minutes=6)).isoformat(),
            "status": "dispatch_requested",
        }
        dispatch, updated, _ = prepare(data, now)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["last_dispatched_at"], now.isoformat())

    def test_confirmed_final_xi_receipt_stops_retries(self):
        now = datetime(2026, 12, 19, 4, 5, tzinfo=timezone.utc)
        data = self.valid_data()
        data["image_delivery"] = {
            "target_match_key": "Team A|Team B|2026-12-19",
            "report_stage": "final_xi",
            "status": "telegram_confirmed",
            "first_sent_at": "2026-12-19T03:00:00+00:00",
            "sent_at": now.isoformat(),
            "telegram_message_id": 123,
            "payload_sha256": "a" * 64,
            "report_data_sha256": "b" * 64,
        }
        dispatch, _, reason = prepare(data, now)
        self.assertFalse(dispatch)
        self.assertIn("receipt", reason)

    def test_wrong_fixture_receipt_does_not_stop_dispatch(self):
        now = datetime(2026, 12, 19, 4, 5, tzinfo=timezone.utc)
        data = self.valid_data()
        data["image_delivery"] = {
            "target_match_key": "Other|Fixture|2026-12-19",
            "report_stage": "final_xi",
            "status": "telegram_confirmed",
            "sent_at": now.isoformat(),
            "telegram_message_id": 123,
        }
        dispatch, _, _ = prepare(data, now)
        self.assertTrue(dispatch)

    def test_watcher_dispatch_is_gated_by_cooldown_output(self):
        from pathlib import Path
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn("id: persist", workflow)
        self.assertIn("python scripts/prepare_xi_report_dispatch.py", workflow)
        self.assertIn("steps.persist.outputs.dispatch == 'true'", workflow)

    def test_dispatch_after_kickoff_runs_final_xi_build_under_strict_gate(self):
        now = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)
        dispatch, updated, reason = prepare(self.valid_data(), now)
        self.assertTrue(dispatch)
        self.assertEqual(updated["xi_report_dispatch"]["status"], "initial_final_xi_send_requested")
        self.assertIn("strict final-XI readiness gate", reason)

    def test_missing_fixture_time_fails_closed(self):
        now = datetime(2026, 12, 19, 4, 5, tzinfo=timezone.utc)
        data = self.valid_data()
        data["target_match"].pop("time")
        with self.assertRaises(SystemExit):
            prepare(data, now)

    def test_unverified_xi_is_still_fail_closed(self):
        now = datetime(2026, 12, 19, 4, 5, tzinfo=timezone.utc)
        data = self.valid_data()
        data["official_playing_xi"]["status"] = "pending"
        with self.assertRaises(SystemExit):
            prepare(data, now)


if __name__ == "__main__":
    unittest.main()
