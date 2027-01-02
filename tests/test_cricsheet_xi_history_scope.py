import unittest
from unittest.mock import patch
from scripts.history_verification import build_verification
from fetch_cricsheet_histories import official_xi_players, verified_t20_appearances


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
        selected = official_xi_players(self.data, True)
        self.assertEqual([p["name"] for p in selected], ["Alpha Player 0", "Beta Player 0"])

    def test_pending_xi_collects_histories_for_entire_published_squad(self):
        selected = official_xi_players(self.data, False)
        self.assertEqual(
            [p["name"] for p in selected],
            ["Alpha Player 0", "Alpha Reserve", "Beta Player 0", "Beta Reserve"],
        )
        self.data["official_playing_xi"]["status"] = "pending"
        self.assertEqual(official_xi_players(self.data, True), [])

    def test_recovery_uses_verified_t20_records_not_mixed_format_row_count(self):
        player = {"name": "Alpha Player 0", "recent_matches": []}
        for i in range(10):
            row = {
                "date": f"2026-11-{i + 1:02d}",
                "opponent": f"Opponent {i}",
                "format": "T20I" if i < 7 else "ODI",
                "gender": "female",
                "source": "https://cricsheet.org/downloads/all_json.zip",
                "match_id": f"match-{i}",
                "batting": {"runs": 1},
                "bowling": {"wickets": 0},
            }
            row["verification"] = build_verification(
                "cricsheet", row["source"], f'{{"match":{i}}}'.encode(),
                "2026-12-25T10:00:00+00:00", row, "Alpha Player 0",
            )
            player["recent_matches"].append(row)
        with patch("fetch_cricsheet_histories.TARGET_GENDER", "female"):
            self.assertEqual(verified_t20_appearances(player, "2026-12-26"), 7)
            data = {
                "target_match": self.match,
                "official_playing_xi": self.data["official_playing_xi"],
                "teams": [
                    {"name": "Alpha", "players": [player]},
                    {"name": "Beta", "players": []},
                ],
            }
            self.assertEqual([p["name"] for p in official_xi_players(data, False)], ["Alpha Player 0"])

    def test_recovery_rejects_missing_gender_and_future_records(self):
        player = {"name": "Alpha Player 0", "recent_matches": [
            {"date": "2026-11-01", "opponent": "A", "format": "T20I",
             "source": "https://example.com/a", "match_id": "a",
             "batting": {"runs": 1}, "bowling": {"wickets": 0}},
            {"date": "2026-12-27", "opponent": "B", "format": "T20I", "gender": "female",
             "source": "https://example.com/b", "match_id": "b",
             "batting": {"runs": 1}, "bowling": {"wickets": 0}},
        ]}
        with patch("fetch_cricsheet_histories.TARGET_GENDER", "female"):
            self.assertEqual(verified_t20_appearances(player, "2026-12-26"), 0)

    def test_fixture_mismatch_returns_no_players(self):
        self.data["official_playing_xi"]["target_match_key"] = "Alpha|Gamma|2026-12-26"
        self.assertEqual(official_xi_players(self.data, True), [])

    def test_malformed_eleven_returns_no_players(self):
        self.data["official_playing_xi"]["teams"]["Beta"].pop()
        self.assertEqual(official_xi_players(self.data, True), [])


if __name__ == "__main__":
    unittest.main()
