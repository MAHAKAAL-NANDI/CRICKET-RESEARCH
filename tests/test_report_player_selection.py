import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from openpyxl import load_workbook
import build_report
from report_player_selection import select_report_players
from build_report import players_for_report, role_group


class ReportPlayerSelectionTests(unittest.TestCase):
    def test_pre_xi_report_keeps_every_published_squad_member(self):
        squad = [{"name": f"Player {i}"} for i in range(15)]
        self.assertEqual(select_report_players(squad, True), squad)

    def test_confirmed_xi_report_narrows_to_first_eleven_verified_players(self):
        xi_order = [{"name": f"Player {i}"} for i in range(11)]
        reserves = [{"name": f"Reserve {i}"} for i in range(4)]
        self.assertEqual(select_report_players(xi_order + reserves, False), xi_order)

    def test_dismissed_player_remains_in_official_xi_history_rows(self):
        xi = [{"name": f"Player {i}"} for i in range(11)]
        dismissed = ["Player 3", "Player 8"]
        self.assertEqual(select_report_players(xi, False, dismissed), xi)

    def test_empty_or_missing_squad_is_safe(self):
        self.assertEqual(select_report_players(None, True), [])

    def test_role_without_explicit_verification_is_unverified(self):
        self.assertEqual(role_group("Bowler"), "Unverified")
        self.assertEqual(role_group("Bowler", False), "Unverified")
        self.assertEqual(role_group("Bowler", True), "Bowler")

    def test_report_builder_keeps_dismissed_players_in_full_squad_history(self):
        squad = [{"name": f"Player {i}"} for i in range(15)]
        selected = players_for_report(squad, False, {"Player 3", "Player 8"})
        self.assertEqual(selected, squad)

    def test_report_builder_keeps_dismissed_players_in_verified_xi_history(self):
        xi = [{"name": f"Player {i}"} for i in range(11)]
        selected = players_for_report(xi, True, {"Player 3", "Player 8"})
        self.assertEqual(selected, xi)

    def _render_player_names(self, xi_verified):
        teams = []
        xi_teams = {}
        for team_index, team_name in enumerate(("Wellington Blaze", "Otago Sparks")):
            players = [
                {
                    "name": f"Team{team_index} Player {index}",
                    "role": "Batsman",
                    "role_verified": True,
                    "recent_matches": [],
                    "history_status": "complete_last_10",
                }
                for index in range(15)
            ]
            teams.append({"name": team_name, "players": players})
            if xi_verified:
                xi_teams[team_name] = [p["name"] for p in players[:11]]

        match = {
            "team_1": "Wellington Blaze",
            "team_2": "Otago Sparks",
            "date": "2020-01-02",
            "time": "10:00",
            "venue": "Test Ground",
            "competition": "Test T20",
            "cricbuzz_match_id": "12345",
        }
        data = {
            "target_match": match,
            "teams": teams,
            "live_state": {
                "last_updated": datetime.now(timezone.utc).isoformat(),
                "cricbuzz_match_id": "12345",
                "source": "https://www.cricbuzz.com/live-cricket-scorecard/12345",
                "dismissed_players": ["Team0 Player 3", "Team0 Player 8"],
            },
            "official_playing_xi": {
                "status": "confirmed" if xi_verified else "pending",
                "target_match_key": "Wellington Blaze|Otago Sparks|2020-01-02",
                "teams": xi_teams,
            },
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "research.json"
            destination = Path(temp_dir) / "report.xlsx"
            source.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(build_report, "SOURCE", source), patch.object(build_report, "DEST", destination):
                build_report.main()
            workbook = load_workbook(destination, read_only=True, data_only=True)
            sheet = workbook["Complete Comparison"]
            left = {
                sheet.cell(row, 1).value
                for row in range(1, sheet.max_row + 1)
                if sheet.cell(row, 2).value == "Batting"
            }
            right = {
                sheet.cell(row, 13).value
                for row in range(1, sheet.max_row + 1)
                if sheet.cell(row, 14).value == "Batting"
            }
            workbook.close()
            return left, right

    def test_rendered_dismissal_status_says_history_rows_are_retained(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "research.json"
            destination = Path(temp_dir) / "report.xlsx"
            data = {
                "target_match": {
                    "team_1": "Wellington Blaze", "team_2": "Otago Sparks",
                    "date": "2020-01-02", "time": "10:00", "venue": "Test Ground",
                    "competition": "Test T20", "cricbuzz_match_id": "12345",
                },
                "teams": [{"name": "Wellington Blaze", "players": [{"name": "Player 1"}]},
                          {"name": "Otago Sparks", "players": [{"name": "Player 2"}]}],
                "live_state": {
                    "last_updated": datetime.now(timezone.utc).isoformat(),
                    "cricbuzz_match_id": "12345",
                    "source": "https://www.cricbuzz.com/live-cricket-scorecard/12345",
                    "dismissed_players": ["Player 1"],
                },
            }
            source.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(build_report, "SOURCE", source), patch.object(build_report, "DEST", destination):
                build_report.main()
            workbook = load_workbook(destination, read_only=True, data_only=True)
            status = workbook["Complete Comparison"]["A3"].value
            workbook.close()
        self.assertIn("player 1", status.casefold())
        self.assertIn("history", status.casefold())
        self.assertIn("retained", status.casefold())
        self.assertNotIn("active-list state is affected", status.casefold())

    def test_rendered_pre_xi_report_contains_full_squads_including_dismissed_players(self):
        left, right = self._render_player_names(xi_verified=False)
        self.assertEqual(len(left), 15)
        self.assertEqual(len(right), 15)
        self.assertIn("Team0 Player 3", left)
        self.assertIn("Team0 Player 8", left)

    def test_rendered_verified_xi_report_contains_exactly_eleven_per_team(self):
        left, right = self._render_player_names(xi_verified=True)
        self.assertEqual(len(left), 11)
        self.assertEqual(len(right), 11)
        self.assertNotIn("Team0 Player 11", left)
        self.assertNotIn("Team1 Player 11", right)


if __name__ == "__main__":
    unittest.main()
