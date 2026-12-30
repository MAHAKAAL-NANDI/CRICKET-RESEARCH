"""Ensure report-code changes trigger an in-place Monitor Room refresh."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MonitorRefreshTriggerTests(unittest.TestCase):
    def test_every_direct_monitor_script_call_is_a_push_trigger(self):
        monitor = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        schedule = (ROOT / ".github/workflows/monitor-schedule.yml").read_text(encoding="utf-8")
        invoked = set(re.findall(r"python(?:3)?\s+(scripts/[A-Za-z0-9_.-]+\.py)", monitor))
        watched = set(re.findall(r'- "(scripts/[^"]+\.py)"', schedule))
        self.assertFalse(invoked - watched, f"Monitor dependencies missing from push filters: {sorted(invoked - watched)}")

    def test_report_rendering_and_validation_changes_trigger_monitor(self):
        workflow = (ROOT / ".github/workflows/monitor-schedule.yml").read_text(encoding="utf-8")
        for path in (
            ".github/workflows/build-report.yml",
            ".github/workflows/monitor-schedule.yml",
            ".github/workflows/cricbuzz-dismissal-monitor.yml",
            "scripts/render_template_image.py",
            "scripts/report_player_selection.py",
            "scripts/report_spec.py",
            "scripts/fixture_time.py",
            "scripts/research_record_utils.py",
            "scripts/cricket_metrics.py",
            "scripts/venue_names.py",
            "scripts/validate_rendered_report.py",
            "scripts/validate_squad_preview.py",
            "scripts/validate_research_ready.py",
            "scripts/telegram_delivery_safety.py",
            "scripts/monitor_room_gate.py",
            "scripts/update_dismissals.py",
            "scripts/live_match_display.py",
            "scripts/player_name_aliases.py",
            "scripts/match_slot.py",
            "scripts/load_fixture_json.py",
            "scripts/poll_cricbuzz_playing_xi.py",
            "scripts/verify_official_board_xi.py",
            "scripts/fetch_match_squads.py",
            "scripts/fetch_cricsheet_histories.py",
            "scripts/fetch_cricket_australia_histories.py",
            "scripts/fetch_bigballsdata_histories.py",
            "scripts/poll_cricbuzz_dismissals.py",
            "scripts/poll_sportmonks_dismissals.py",
            "scripts/cleanup_completed_match.py",
            "scripts/persist_research_data.py",
            "scripts/build_report.py",
            "scripts/xi_validation.py",
            "scripts/poll_official_xi.py",
        ):
            with self.subTest(path=path):
                self.assertIn(f'- "{path}"', workflow)


if __name__ == "__main__":
    unittest.main()
