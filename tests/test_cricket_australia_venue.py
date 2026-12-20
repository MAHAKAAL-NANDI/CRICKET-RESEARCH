import unittest

from scripts.fetch_cricket_australia_venue import scorecard_record, venue_metrics, build_same_ground

class CricketAustraliaVenueTests(unittest.TestCase):
    def fixture_and_card(self):
        fixture = {
            "id": 10,
            "startDateTime": "2026-12-20T08:00:00Z",
            "isCompleted": True,
            "gameType": "T20 Domestic",
            "resultText": "Melbourne Stars Men win by 5 wickets",
        }
        card = {
            "fixture": {"id": 10, "innings": [
                {"inningNumber": 1, "battingTeamId": 2, "runsScored": 150,
                 "numberOfWicketsFallen": 8, "oversBowled": "20"},
                {"inningNumber": 2, "battingTeamId": 1, "runsScored": 151,
                 "numberOfWicketsFallen": 5, "oversBowled": "18.4"},
            ], "competition": {"name": "KFC BBL|16"}},
            "homeTeam": {"id": 1, "name": "Melbourne Stars Men", "isMatchWinner": True},
            "awayTeam": {"id": 2, "name": "Brisbane Heat Men", "isMatchWinner": False},
            "venue": {"id": 456, "name": "Junction Oval"},
        }
        return fixture, card

    def test_exact_venue_scorecard_is_normalized(self):
        fixture, card = self.fixture_and_card()
        row = scorecard_record(fixture, card, "2026-12-21", "456", "Junction Oval, Melbourne")
        self.assertEqual(row["teams"], "Brisbane Heat Men vs Melbourne Stars Men")
        self.assertEqual(row["score"], "150/8 (20) vs 151/5 (18.4)")
        self.assertEqual(row["result"], "Melbourne Stars Men won by 5 wickets")
        self.assertIn("cricket.com.au", row["source"])

    def test_rejects_wrong_venue_and_target_date(self):
        fixture, card = self.fixture_and_card()
        self.assertIsNone(scorecard_record(fixture, card, "2026-12-21", "999", "Junction Oval"))
        self.assertIsNone(scorecard_record(fixture, card, "2026-12-20", "456", "Junction Oval"))

    def test_womens_matches_are_not_mislabelled_as_mens_same_ground_form(self):
        rows = [{
            "date": "2026-12-01",
            "teams": "Melbourne Stars Women vs Brisbane Heat Women",
            "score": "150/8 (20) vs 151/5 (18.4)",
            "result": "Brisbane Heat Women won by 5 wickets",
            "venue": "Junction Oval",
            "source": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=99",
        }]
        same = build_same_ground(rows, ["Melbourne Stars Men", "Brisbane Heat Men"])
        self.assertEqual(same["by_team"]["Melbourne Stars Men"], [])
        self.assertEqual(same["by_team"]["Brisbane Heat Men"], [])
    def test_same_ground_rows_are_team_specific_and_metrics_are_sourced(self):
        rows = []
        for day in range(1, 6):
            rows.append({
                "date": f"2026-12-0{day}",
                "teams": "Melbourne Stars Men vs Brisbane Heat Men",
                "score": "150/8 (20) vs 151/5 (18.4)",
                "result": "Brisbane Heat Men won by 5 wickets",
                "venue": "Junction Oval",
                "source": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=" + str(day),
            })
        same = build_same_ground(rows, ["Melbourne Stars Men", "Brisbane Heat Men"])
        self.assertTrue(same["verified"])
        self.assertTrue(same["by_team_checked"])
        self.assertEqual(len(same["by_team"]["Melbourne Stars Men"]), 5)
        self.assertEqual(len(same["by_team"]["Brisbane Heat Men"]), 5)
        metrics = venue_metrics(rows[:1])
        self.assertEqual(metrics["sample_count"], 1)
        self.assertEqual(metrics["highest_successful_chase"], 151)
        no_suffix = dict(rows[0], result="Brisbane Heat won by 5 wickets")
        self.assertEqual(venue_metrics([no_suffix])["highest_successful_chase"], 151)

if __name__ == "__main__":
    unittest.main()
