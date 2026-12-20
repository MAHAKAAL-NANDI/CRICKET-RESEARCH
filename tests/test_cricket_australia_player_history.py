import unittest

from scripts.fetch_cricket_australia_histories import parse, batting

class CricketAustraliaPlayerHistoryTests(unittest.TestCase):
    def test_scorecard_player_ids_resolve_to_sourced_batting_and_bowling(self):
        fixture = {
            "id": 40723, "startDateTime": "2026-12-18T08:15:00Z",
            "homeTeamId": 108, "awayTeamId": 104,
            "gameType": "T20 Domestic",
            "competition": {"name": "KFC BBL|16"},
        }
        card = {
            "fixture": {"id": 40723, "innings": [
                {"inningNumber": 1, "battingTeamId": 104, "bowlingTeamId": 108,
                 "batsmen": [{"playerId": 196, "runsScored": 19, "ballsFaced": 16,
                              "foursScored": 2, "sixesScored": 0, "dismissalText": "caught"}],
                 "bowlers": [{"playerId": 456, "oversBowled": "4", "maidensBowled": 0,
                              "runsConceded": 32, "wicketsTaken": 1, "economy": 8.0}]},
            ]},
            "homeTeam": {"id": 108, "name": "Melbourne Stars Men"},
            "awayTeam": {"id": 104, "name": "Adelaide Strikers Men"},
            "venue": {"name": "MCG"},
            "players": [
                {"id": 196, "displayName": "Ben Stokes"},
                {"id": 456, "displayName": "Craig Overton"},
            ],
        }
        result = parse(fixture, card, {"ben stokes": "Ben Stokes", "craig overton": "Craig Overton"}, "2026-12-21")
        self.assertIn("ben stokes", result)
        self.assertIn("craig overton", result)
        self.assertEqual(result["ben stokes"]["batting"]["runs"], 19)
        self.assertEqual(result["ben stokes"]["bowling"]["status"], "did_not_bowl")
        self.assertEqual(result["craig overton"]["bowling"]["wickets"], 1)
        self.assertEqual(result["ben stokes"]["venue"], "MCG")

    def test_yet_to_bat_is_not_a_zero_run_innings(self):
        row = {"playerId": 196, "runsScored": 0, "ballsFaced": 0, "dismissalText": "yet to bat"}
        self.assertEqual(batting(row, {"196": "Ben Stokes"}), (None, None))

if __name__ == "__main__":
    unittest.main()
