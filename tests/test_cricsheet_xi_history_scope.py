import unittest
from fetch_cricsheet_histories import official_xi_players


class CricsheetXIHistoryScopeTests(unittest.TestCase):
    def setUp(self):
        self.match = {"team_1": "Alpha", "team_2": "Beta", "date": "2026-12-26"}
        self.xi_names = {
            "Alpha": [f"Alpha Player {i}" for i in range(11)],
            "Beta": [f"Beta Player {i}" for i in range(11)],
        }
        self.data = {
            "target_match": self.match,
            "official_playing_xi": {
                "status": "confirmed",
                "target_match_key": "Alpha|Beta|2026-12-26",
                "teams": self.xi_names,
            },
            "teams": [
                {"name": "Alpha", "players": [
                    {"name": "Alpha Player 0", "recent_matches": []},
                    {"name": "Alpha Reserve", "recent_matches": []},
                ]},
                {"name": "Beta", "players": [
                    {"name": "Beta Player 0", "recent_matches": []},
                    {"name": "Beta Reserve", "recent_matches": []},
                ]},
            ],
        }

    def test_only_confirmed_xi_players_are_eligible(self):
        selected = official_xi_players(self.data, True, slot="2")
        self.assertEqual([p["name"] for p in selected], ["Alpha Player 0", "Beta Player 0"])

    def test_setup_two_pending_xi_collects_entire_published_squad(self):
        selected = official_xi_players(self.data, False, slot="2")
        self.assertEqual(
            [p["name"] for p in selected],
            ["Alpha Player 0", "Alpha Reserve", "Beta Player 0", "Beta Reserve"],
        )
        self.data["official_playing_xi"]["status"] = "pending"
        self.assertEqual(official_xi_players(self.data, True, slot="2"), [])

    def test_setup_one_defers_player_histories_until_official_xi(self):
        self.assertEqual(official_xi_players(self.data, False, slot="1"), [])
        selected = official_xi_players(self.data, True, slot="1")
        self.assertEqual([p["name"] for p in selected], ["Alpha Player 0", "Beta Player 0"])

    def test_fixture_mismatch_returns_no_players(self):
        self.data["official_playing_xi"]["target_match_key"] = "Alpha|Gamma|2026-12-26"
        self.assertEqual(official_xi_players(self.data, True, slot="2"), [])

    def test_malformed_eleven_returns_no_players(self):
        self.data["official_playing_xi"]["teams"]["Beta"].pop()
        self.assertEqual(official_xi_players(self.data, True, slot="2"), [])


if __name__ == "__main__":
    unittest.main()
