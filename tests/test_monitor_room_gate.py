import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.monitor_room_gate import validate_monitor_room_activation


class MonitorRoomGateTests(unittest.TestCase):
    def valid_data(self):
        match = {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-30"}
        teams = {
            "Team A": [f"A Player {i}" for i in range(1, 12)],
            "Team B": [f"B Player {i}" for i in range(1, 12)],
        }
        key = "Team A|Team B|2026-12-30"
        now = datetime.now(timezone.utc)
        return {
            "target_match": match,
            "official_playing_xi": {
                "status": "confirmed",
                "target_match_key": key,
                "source": "https://www.icc-cricket.com/matches/example",
                "announced_at": now.isoformat(),
                "teams": teams,
            },
            "teams": [
                {"name": team, "players": [{"name": name} for name in names]}
                for team, names in teams.items()
            ],
            "image_delivery": {
                "target_match_key": key,
                "report_stage": "final_xi",
                "status": "telegram_confirmed",
                "telegram_message_id": 12345,
                "sent_at": now.isoformat(),
                "payload_sha256": "a" * 64,
                "report_data_sha256": "b" * 64,
            },
        }

    def test_activates_only_after_final_report_and_exact_xi_receipt(self):
        ready, reason = validate_monitor_room_activation(self.valid_data())
        self.assertTrue(ready, reason)

    def test_blocks_when_no_telegram_receipt_exists(self):
        data = self.valid_data()
        data.pop("image_delivery")
        ready, reason = validate_monitor_room_activation(data)
        self.assertFalse(ready)
        self.assertIn("receipt", reason.lower())

    def test_blocks_squad_preview_receipt(self):
        data = self.valid_data()
        data["image_delivery"]["report_stage"] = "squad_preview"
        ready, reason = validate_monitor_room_activation(data)
        self.assertFalse(ready)
        self.assertIn("final-xi", reason.lower())

    def test_blocks_receipt_for_another_fixture(self):
        data = self.valid_data()
        data["image_delivery"]["target_match_key"] = "Other A|Other B|2026-12-30"
        ready, reason = validate_monitor_room_activation(data)
        self.assertFalse(ready)
        self.assertIn("different fixture", reason)

    def test_blocks_invalid_telegram_message_id(self):
        data = self.valid_data()
        data["image_delivery"]["telegram_message_id"] = True
        ready, reason = validate_monitor_room_activation(data)
        self.assertFalse(ready)
        self.assertIn("message ID", reason)

    def test_blocks_missing_report_hashes(self):
        data = self.valid_data()
        data["image_delivery"]["payload_sha256"] = ""
        ready, reason = validate_monitor_room_activation(data)
        self.assertFalse(ready)
        self.assertIn("SHA-256", reason)

    def test_blocks_unverified_or_untrimmed_xi(self):
        data = self.valid_data()
        data["teams"][0]["players"].append({"name": "Extra squad player"})
        ready, reason = validate_monitor_room_activation(data)
        self.assertFalse(ready)
        self.assertIn("exactly 11", reason)

    def test_blocks_timezone_naive_or_future_receipt_timestamp(self):
        data = self.valid_data()
        data["image_delivery"]["sent_at"] = "2026-12-30T00:00:00"
        ready, reason = validate_monitor_room_activation(data)
        self.assertFalse(ready)
        self.assertIn("timezone", reason.lower())

    def test_workflow_checks_activation_gate_before_live_polling_and_cleanup(self):
        workflow = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        gate = workflow.index("validate_monitor_room_activation")
        poll = workflow.index("name: Poll live Cricbuzz scorecard")
        cleanup = workflow.index("name: Delete active fixture data after verified completion")
        self.assertLess(gate, poll)
        self.assertLess(gate, cleanup)
        self.assertIn('echo "skip=true" >> "$GITHUB_OUTPUT"', workflow)


if __name__ == "__main__":
    unittest.main()
