import unittest

from scripts.fetch_cricket_australia_histories import parse, batting, annotate_coverage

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


    def test_zero_history_is_only_marked_complete_after_documented_source_search(self):
        data={
            "cricsheet_archives_checked":0,
            "cricket_australia_player_history_fixtures_checked":250,
            "cricket_australia_player_history_checked_at":"2026-12-20T12:00:00+00:00",
            "cricket_australia_player_history_any_records":True,
            "cricket_australia_player_history_scope":"Men's BBL T20 official scorecards",
            "teams":[{"name":"Team A","players":[
                {"name":"Established Player","recent_matches":[{"date":"2026-12-18","source":"https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=1"}]},
                {"name":"New Player","recent_matches":[]}
            ]}],
        }
        annotate_coverage(data,"2026-12-20T12:00:00+00:00")
        player=data["teams"][0]["players"][0]
        self.assertEqual(player["history_required_records"],1)
        self.assertEqual(player["history_verified_records"],0)
        self.assertEqual(player["history_status"],"no_verified_records_in_checked_sources")
        self.assertTrue(player["history_search_complete"])
        self.assertIn("Cricket Australia official scorecards",player["history_sources_checked"])

    def test_zero_history_is_not_verified_if_no_player_records_were_found_anywhere(self):
        data={
            "cricsheet_archives_checked":0,
            "cricket_australia_player_history_fixtures_checked":250,
            "cricket_australia_player_history_any_records":True,
            "cricket_australia_player_history_scope":"Men's BBL T20 official scorecards",
            "teams":[{"name":"Team A","players":[{"name":"New Player","recent_matches":[]}]}],
        }
        annotate_coverage(data,"2026-12-20T12:00:00+00:00")
        player=data["teams"][0]["players"][0]
        self.assertFalse(player["history_search_complete"])

    def test_yet_to_bat_is_not_a_zero_run_innings(self):
        row = {"playerId": 196, "runsScored": 0, "ballsFaced": 0, "dismissalText": "yet to bat"}
        self.assertEqual(batting(row, {"196": "Ben Stokes"}), (None, None))

if __name__ == "__main__":
    unittest.main()
