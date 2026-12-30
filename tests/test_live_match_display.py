import unittest

from scripts.live_match_display import extract_live_display


class LiveMatchDisplayTests(unittest.TestCase):
    def setUp(self):
        self.names_a = [f"Team A Player {i}" for i in range(1, 12)]
        self.names_b = [f"Team B Player {i}" for i in range(1, 12)]
        self.research = {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-31"},
            "official_playing_xi": {"status": "confirmed", "target_match_key": "Team A|Team B|2026-12-31", "teams": {
                "Team A": self.names_a, "Team B": self.names_b}},
            "teams": [
                {"name": "Team A", "players": [{"name": n} for n in self.names_a]},
                {"name": "Team B", "players": [{"name": n} for n in self.names_b]},
            ],
        }
        self.scorecard = {"scoreCard": [{
            "batTeamDetails": {"batTeamName": "Team A", "batsmenData": {
                "1": {"batName": self.names_a[0]},
                "2": {"batName": self.names_a[1]},
                "3": {"batName": self.names_a[2], "status": "did not bat"},
            }},
            "bowlTeamDetails": {"bowlersData": {}},
        }]}

    def test_current_pair_and_bowler_come_from_live_miniscore(self):
        live = {"miniscore": {
            "batsmanStriker": {"name": self.names_a[0]},
            "batsmanNonStriker": {"name": self.names_a[1]},
            "bowlerStriker": {"name": self.names_b[0]},
        }}
        result = extract_live_display(self.scorecard, self.research, "Cricbuzz public", live)
        self.assertEqual(result["current_batters"], self.names_a[:2])
        self.assertEqual(result["current_bowler"], self.names_b[0])
        self.assertEqual(result["next_expected_batter"], self.names_a[2])
        self.assertEqual(result["batting_team"], "Team A")
        self.assertEqual(result["bowling_team"], "Team B")

    def test_dismissed_batter_is_removed_from_live_pair_even_if_miniscore_lags(self):
        self.research["live_state"] = {"dismissed_players": [self.names_a[0]]}
        live = {"miniscore": {
            "batsmanStriker": {"name": self.names_a[0]},
            "batsmanNonStriker": {"name": self.names_a[1]},
            "bowlerStriker": {"name": self.names_b[0]},
        }}
        result = extract_live_display(self.scorecard, self.research, "Cricbuzz public", live)
        self.assertEqual(result["current_batters"], [self.names_a[1]])

    def test_unknown_or_missing_live_players_are_not_guessed(self):
        live = {"miniscore": {
            "batsmanStriker": {"name": "Unknown player"},
            "batsmanNonStriker": {},
            "bowlerStriker": {"name": "Unknown bowler"},
        }}
        result = extract_live_display(self.scorecard, self.research, "Cricbuzz public", live)
        self.assertEqual(result["current_batters"], [])
        self.assertEqual(result["current_bowler"], "")
        self.assertEqual(result["next_expected_bowler"], "")

    def test_next_bowler_must_be_from_bowling_xi(self):
        live = {"miniscore": {
            "batsmanStriker": {"name": self.names_a[0]},
            "batsmanNonStriker": {"name": self.names_a[1]},
            "bowlerStriker": {"name": self.names_b[0]},
            "nextBowler": self.names_a[2],
        }}
        result = extract_live_display(self.scorecard, self.research, "Cricbuzz public", live)
        self.assertEqual(result["next_expected_bowler"], "")

    def test_complete_batting_order_identifies_next_unstarted_batter(self):
        rows = {}
        for index, name in enumerate(self.names_a, start=1):
            rows[str(index)] = {
                "batName": name,
                "runs": 0 if index >= 3 else index,
                "balls": 0 if index >= 3 else index,
                "outDesc": "",
            }
        self.scorecard["scoreCard"][0]["batTeamDetails"]["batsmenData"] = rows
        live = {"miniscore": {
            "batsmanStriker": {"name": self.names_a[0]},
            "batsmanNonStriker": {"name": self.names_a[1]},
            "bowlerStriker": {"name": self.names_b[0]},
        }}
        result = extract_live_display(self.scorecard, self.research, "Cricbuzz public", live)
        self.assertEqual(result["next_expected_batter"], self.names_a[2])

    def test_does_not_guess_next_batter_or_bowler(self):
        self.scorecard["scoreCard"][0]["batTeamDetails"]["batsmenData"].pop("3")
        live = {"miniscore": {
            "batsmanStriker": {"name": self.names_a[0]},
            "batsmanNonStriker": {"name": self.names_a[1]},
            "bowlerStriker": {"name": self.names_b[0]},
        }}
        result = extract_live_display(self.scorecard, self.research, "Cricbuzz public", live)
        self.assertEqual(result["next_expected_batter"], "")
        self.assertEqual(result["next_expected_bowler"], "")

    def test_rejects_unverified_or_mismatched_xi(self):
        self.research["official_playing_xi"]["teams"]["Team A"] = self.names_a[:-1]
        self.assertEqual(extract_live_display(self.scorecard, self.research, "test", {}), {})


if __name__ == "__main__":
    unittest.main()
