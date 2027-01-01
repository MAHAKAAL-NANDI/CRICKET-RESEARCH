import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from report_player_selection import select_report_players
from build_report import players_for_report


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

    def test_report_builder_keeps_dismissed_players_in_full_squad_history(self):
        squad = [{"name": f"Player {i}"} for i in range(15)]
        selected = players_for_report(squad, False, {"Player 3", "Player 8"})
        self.assertEqual(selected, squad)

    def test_report_builder_keeps_dismissed_players_in_verified_xi_history(self):
        xi = [{"name": f"Player {i}"} for i in range(11)]
        selected = players_for_report(xi, True, {"Player 3", "Player 8"})
        self.assertEqual(selected, xi)


if __name__ == "__main__":
    unittest.main()
