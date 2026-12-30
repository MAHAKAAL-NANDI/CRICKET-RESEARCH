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

    def test_current_batters_bowler_and_explicit_next_players(self):
        payload = {"scoreCard": [{
            "batTeamDetails": {"batTeamName": "Team A", "batsmenData": {
                "1": {"batName": self.names_a[0], "isBatting": True},
                "2": {"batName": self.names_a[1], "isBatting": True},
                "3": {"batName": self.names_a[2], "status": "did not bat"},
            }},
            "bowlTeamDetails": {"bowlersData": {
                "1": {"bowlName": self.names_b[0], "isBowling": True},
            }},
            "nextBowler": self.names_b[1],
        }]}
        result = extract_live_display(payload, self.research, "Cricbuzz test scorecard")
        self.assertEqual(result["current_batters"], self.names_a[:2])
        self.assertEqual(result["next_expected_batter"], self.names_a[2])
        self.assertEqual(result["current_bowler"], self.names_b[0])
        self.assertEqual(result["next_expected_bowler"], self.names_b[1])
        self.assertEqual(result["batting_team"], "Team A")
        self.assertEqual(result["bowling_team"], "Team B")

    def test_does_not_guess_next_batter_or_bowler(self):
        payload = {"scoreCard": [{
            "batTeamDetails": {"batTeamName": "Team A", "batsmenData": {
                "1": {"batName": self.names_a[0], "isBatting": True},
                "2": {"batName": self.names_a[1], "isBatting": True},
            }},
            "bowlTeamDetails": {"bowlersData": {
                "1": {"bowlName": self.names_b[0], "isBowling": True},
            }},
        }]}
        result = extract_live_display(payload, self.research, "test")
        self.assertEqual(result["next_expected_batter"], "")
        self.assertEqual(result["next_expected_bowler"], "")

    def test_rejects_unverified_or_mismatched_xi(self):
        self.research["official_playing_xi"]["teams"]["Team A"] = self.names_a[:-1]
        self.assertEqual(extract_live_display({"scoreCard": []}, self.research, "test"), {})


if __name__ == "__main__":
    unittest.main()
