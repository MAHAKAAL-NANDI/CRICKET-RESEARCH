import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.monitor_room_gate import validate_monitor_room_activation


class MonitorRoomGateTests(unittest.TestCase):
    def valid_data(self):
        key = "Team A|Team B|2026-12-30"
        return {
            "target_match": {
                "team_1": "Team A",
                "team_2": "Team B",
                "date": "2026-12-30",
                "time": "11:00 PM IST",
            },
            # GOOGLE IT's verified published-squad report is sufficient.
            # Official XI verification is handled independently by its watchdog.
            "image_delivery": {
                "target_match_key": key,
                "report_stage": "squad_preview",
                "status": "telegram_confirmed",
                "telegram_message_id": 12345,
                "first_sent_at": "2026-12-30T15:00:00+00:00",
                "sent_at": "2026-12-30T15:00:00+00:00",
                "payload_sha256": "a" * 64,
                "report_data_sha256": "b" * 64,
            },
        }

    def test_activates_at_kickoff_minus_one_hour_without_waiting_for_xi(self):
        now = datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)  # 22:00 IST
        ready, reason = validate_monitor_room_activation(self.valid_data(), now=now)
        self.assertTrue(ready, reason)

    def test_waits_until_exact_kickoff_minus_one_hour_boundary(self):
        now = datetime(2026, 12, 30, 16, 29, tzinfo=timezone.utc)
        ready, reason = validate_monitor_room_activation(self.valid_data(), now=now)
        self.assertFalse(ready)
        self.assertIn("one-hour", reason)

    def test_accepts_final_xi_receipt_as_well_as_squad_preview(self):
        data = self.valid_data()
        data["image_delivery"]["report_stage"] = "final_xi"
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertTrue(ready, reason)

    def test_activates_from_squad_preview_delivery_receipt(self):
        data = self.valid_data()
        data["squad_preview_delivery"] = data.pop("image_delivery")
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertTrue(ready, reason)

    def test_uses_valid_squad_preview_receipt_when_image_receipt_is_stale(self):
        data = self.valid_data()
        data["squad_preview_delivery"] = dict(data["image_delivery"])
        data["squad_preview_delivery"]["telegram_message_id"] = 67890
        data["image_delivery"]["target_match_key"] = "Old Team A|Old Team B|2026-12-30"
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertTrue(ready, reason)

    def test_blocks_when_no_telegram_receipt_exists(self):
        data = self.valid_data()
        data.pop("image_delivery")
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertFalse(ready)
        self.assertIn("receipt", reason.lower())

    def test_blocks_receipt_for_another_fixture(self):
        data = self.valid_data()
        data["image_delivery"]["target_match_key"] = "Other A|Other B|2026-12-30"
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertFalse(ready)
        self.assertIn("different fixture", reason)

    def test_blocks_invalid_telegram_message_id(self):
        data = self.valid_data()
        data["image_delivery"]["telegram_message_id"] = True
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertFalse(ready)
        self.assertIn("message ID", reason)

    def test_blocks_missing_report_hashes(self):
        data = self.valid_data()
        data["image_delivery"]["payload_sha256"] = ""
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertFalse(ready)
        self.assertIn("SHA-256", reason)

    def test_blocks_timezone_naive_or_post_kickoff_report_receipt(self):
        data = self.valid_data()
        data["image_delivery"]["first_sent_at"] = "2026-12-30T15:00:00"
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertFalse(ready)
        self.assertIn("timezone", reason.lower())
        data["image_delivery"]["first_sent_at"] = "2026-12-30T18:00:00+00:00"
        ready, reason = validate_monitor_room_activation(
            data, now=datetime(2026, 12, 30, 16, 30, tzinfo=timezone.utc)
        )
        self.assertFalse(ready)
        self.assertIn("before kickoff", reason)

    def test_workflow_checks_activation_gate_before_live_polling_and_cleanup(self):
        workflow = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        gate = workflow.index("validate_monitor_room_activation")
        poll = workflow.index("name: Poll live Cricbuzz scorecard")
        cleanup = workflow.index("name: Delete active fixture data after verified completion")
        self.assertLess(gate, poll)
        self.assertLess(gate, cleanup)
        self.assertIn('echo "skip=true" >> "$GITHUB_OUTPUT"', workflow)
        espn = workflow.index("name: Supplement official-XI player histories from ESPNcricinfo")
        ledger = workflow.index("name: Refresh player-history ledger after XI filtering and history updates")
        poll = workflow.index("name: Poll live Cricbuzz scorecard")
        self.assertLess(espn, ledger)
        self.assertLess(ledger, poll)
        self.assertIn("python scripts/fetch_espn_player_histories.py", workflow)
        self.assertIn("python scripts/update_player_history_ledger.py", workflow)

    def test_monitor_scheduler_supports_five_minute_schedule_and_manual_recovery(self):
        workflow = (ROOT / ".github/workflows/monitor-schedule.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "*/5 * * * *"', workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("push:", workflow)
        self.assertIn("scripts/fetch_cricbuzz_player_histories.py", workflow)
        self.assertIn("scripts/fetch_espn_player_histories.py", workflow)
        self.assertIn("./.github/workflows/cricbuzz-dismissal-monitor.yml", workflow)
        self.assertIn('slot: ["1", "2"]', workflow)

    def test_official_xi_watcher_does_not_restart_google_it_research_every_five_minutes(self):
        workflow = (ROOT / ".github/workflows/official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "*/5 * * * *"', workflow)
        self.assertIn("python scripts/poll_official_xi.py --timeout-seconds 0", workflow)
        self.assertNotIn("research-only.yml", workflow)
        self.assertNotIn("force_refresh=true", workflow.split("Dispatch final XI report build for this fixture")[0])
        self.assertIn("gh workflow run build-report.yml", workflow)
        self.assertIn("-f live_refresh=true", workflow)
        self.assertIn("steps.verify.outputs.confirmed == 'true'", workflow)

    def test_google_it_workflow_sends_verified_published_squad_without_xi(self):
        workflow = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn('echo "stage=squad_preview" >> "$GITHUB_OUTPUT"', workflow)
        self.assertIn('or (report_stage == "squad_preview" and preview_ready)', workflow)
        self.assertNotIn("Published-squad previews are internal-only.", workflow)


if __name__ == "__main__":
    unittest.main()
