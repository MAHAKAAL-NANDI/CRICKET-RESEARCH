import unittest

from scripts.fetch_cricket_australia_h2h import parse_scorecard, norm_team

class CricketAustraliaH2HTests(unittest.TestCase):
    def fixture(self):
        row = {
            "id": 23782, "startDateTime": "2026-01-02T08:15:00Z",
            "isCompleted": True, "gameType": "T20 Domestic",
            "resultText": "Brisbane Heat win by 5 wickets",
        }
        card = {
            "fixture": {"id": 23782, "homeTeamId": 103, "awayTeamId": 108,
                "homeTeam": {"id": 103, "name": "Brisbane Heat Men", "nameOverride": "Brisbane Heat Men"},
                "awayTeam": {"id": 108, "name": "Melbourne Stars Men", "nameOverride": "Melbourne Stars Men"},
                "venue": {"id": 4, "name": "MCG"},
                "innings": [
                    {"inningNumber": 1, "battingTeamId": 108, "runsScored": 150,
                     "numberOfWicketsFallen": 8, "oversBowled": "20.0"},
                    {"inningNumber": 2, "battingTeamId": 103, "runsScored": 151,
                     "numberOfWicketsFallen": 5, "oversBowled": "18.4"},
                ],
                "competition": {"name": "KFC BBL|15"}},
        }
        return row, card

    def test_parses_exact_official_scorecard(self):
        row, card = self.fixture()
        record = parse_scorecard(row, card, "2026-12-21", ["108", "103"],
                                  ["Melbourne Stars Men", "Brisbane Heat Men"])
        self.assertEqual(record["teams"], "Melbourne Stars Men vs Brisbane Heat Men")
        self.assertEqual(record["score"], "150/8 (20.0) vs 151/5 (18.4)")
        self.assertEqual(record["result"], "Brisbane Heat won by 5 wickets")
        self.assertIn("cricket.com.au", record["source"])

    def test_rejects_womens_fixture_for_mens_target(self):
        row, card = self.fixture()
        card["fixture"]["homeTeam"]["name"] = "Brisbane Heat Women"
        card["fixture"]["homeTeam"]["nameOverride"] = "Brisbane Heat Women"
        self.assertIsNone(parse_scorecard(row, card, "2026-12-21", ["108", "103"],
                                           ["Melbourne Stars Men", "Brisbane Heat Men"]))

    def test_team_normalization_never_merges_women_and_men(self):
        self.assertEqual(norm_team("Melbourne Stars Men"), norm_team("Melbourne Stars"))
        self.assertNotEqual(norm_team("Melbourne Stars Men"), norm_team("Melbourne Stars Women"))

if __name__ == "__main__":
    unittest.main()
