import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "fetch_cricket_australia_histories.py"
SPEC = importlib.util.spec_from_file_location("ca_histories", MODULE_PATH)
CA = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CA)


class CricketAustraliaPlayerIdTests(unittest.TestCase):
    def test_batting_accepts_batsman_id(self):
        player, stats = CA.batting({"batsmanId": 42, "runsScored": 17, "ballsFaced": 9}, {"42": "Riley Kingsell"})
        self.assertEqual(player, "Riley Kingsell")
        self.assertEqual(stats["runs"], 17)
        self.assertEqual(stats["balls"], 9)

    def test_bowling_accepts_bowler_id(self):
        player, stats = CA.bowling({"bowlerId": 77, "wicketsTaken": 2, "runsConceded": 24}, {"77": "Bryce Jackson"})
        self.assertEqual(player, "Bryce Jackson")
        self.assertEqual(stats["wickets"], 2)
        self.assertEqual(stats["runs"], 24)

    def test_parse_maps_alternate_roster_id_to_batting_row(self):
        fixture = {
            "id": 123,
            "startDateTime": "2026-01-01T00:00:00Z",
            "homeTeamId": 1,
            "awayTeamId": 2,
            "homeTeam": {"name": "Home"},
            "awayTeam": {"name": "Away"},
        }
        card = {
            "fixture": {
                **fixture,
                "innings": [{
                    "battingTeamId": 1,
                    "bowlingTeamId": 2,
                    "batsmen": [{"batsmanId": 42, "runsScored": 17, "ballsFaced": 9}],
                }],
            },
            "players": [
                {"playerId": 42, "displayName": "Riley Kingsell", "teamId": 1},
                {"id": 77, "displayName": "Opponent", "teamId": 2},
            ],
        }
        result = CA.parse(fixture, card, {"riley kingsell": "Riley Kingsell"}, "2026-02-01")
        row = result["riley kingsell"]
        self.assertEqual(row["batting"]["runs"], 17)
        self.assertEqual(row["opponent"], "Away")

    def test_unmatched_identifier_is_not_fuzzy_matched(self):
        player, stats = CA.batting({"batsmanId": 999, "runsScored": 20}, {"42": "Riley Kingsell"})
        self.assertIsNone(player)
        self.assertIsNone(stats)


if __name__ == "__main__":
    unittest.main()
