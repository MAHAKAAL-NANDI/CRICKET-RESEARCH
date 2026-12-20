import unittest

from scripts.fetch_match_squads import merge_squad_players, official_xi_for_fixture

class SquadHistoryPreservationTests(unittest.TestCase):
    def test_same_player_keeps_history_and_role_on_squad_refresh(self):
        old_team = {
            "name": "Melbourne Stars Men",
            "players": [{
                "name": "Peter Siddle",
                "role": "Bowler",
                "recent_matches": [{"date": "2026-12-18", "match_id": "ca_fixture_40723"}],
                "history_required_records": 1,
                "history_status": "partial_verified_history",
            }]
        }
        merged = merge_squad_players(old_team, ["Peter Siddle", "New Player"], "https://www.cricket.com.au/news/preview")
        self.assertEqual(merged[0]["role"], "Bowler")
        self.assertEqual(len(merged[0]["recent_matches"]), 1)
        self.assertEqual(merged[0]["history_required_records"], 1)
        self.assertEqual(merged[1]["recent_matches"], [])
        self.assertEqual(merged[1]["history_required_records"], 10)

    def test_only_exact_fixture_confirmed_xi_replaces_full_squad(self):
        xi = {
            "official_playing_xi": {
                "status": "confirmed",
                "target_match_key": "Team A|Team B|2026-12-21",
                "teams": {"Team A": [f"A{i}" for i in range(11)], "Team B": [f"B{i}" for i in range(11)]},
            }
        }
        selected = official_xi_for_fixture(xi, "Team A|Team B|2026-12-21", ["Team A", "Team B"])
        self.assertEqual(len(selected["Team A"]), 11)
        self.assertIsNone(official_xi_for_fixture(xi, "Team A|Team B|2026-12-22", ["Team A", "Team B"]))

    def test_invalid_or_partial_xi_never_truncates_squad(self):
        data = {
            "official_playing_xi": {
                "status": "confirmed",
                "target_match_key": "Team A|Team B|2026-12-21",
                "teams": {"Team A": [f"A{i}" for i in range(11)], "Team B": [f"B{i}" for i in range(10)]},
            }
        }
        self.assertIsNone(official_xi_for_fixture(data, "Team A|Team B|2026-12-21", ["Team A", "Team B"]))

if __name__ == "__main__":
    unittest.main()
