import unittest

from scripts.fetch_cricket_australia_team_form import parse_team_form, norm_team

class CricketAustraliaTeamFormTests(unittest.TestCase):
    def fixture(self):
        row={"id":23782,"startDateTime":"2026-01-02T08:15:00Z","isCompleted":True,"gameType":"T20 Domestic","resultText":"Brisbane Heat win by 5 wickets"}
        card={"fixture":{"id":23782,
            "homeTeam":{"id":103,"name":"Brisbane Heat Men","isMatchWinner":True},
            "awayTeam":{"id":108,"name":"Melbourne Stars Men","isMatchWinner":False},
            "venue":{"name":"MCG"},"innings":[
            {"inningNumber":1,"battingTeamId":108,"runsScored":150,"numberOfWicketsFallen":8,"oversBowled":"20.0"},
            {"inningNumber":2,"battingTeamId":103,"runsScored":151,"numberOfWicketsFallen":5,"oversBowled":"18.4"}]}}
        return row,card

    def test_parses_target_team_form_from_official_scorecard(self):
        row,card=self.fixture()
        record=parse_team_form(row,card,"2026-12-21","108","Melbourne Stars Men","T20")
        self.assertEqual(record["opponent"],"Brisbane Heat Men")
        self.assertEqual(record["score"],"150/8 (20.0)")
        self.assertEqual(record["opponent_score"],"151/5 (18.4)")
        self.assertEqual(record["result"],"Lost")
        self.assertIn("cricket.com.au",record["source"])

    def test_rejects_wrong_fixture_id_or_future_match(self):
        row,card=self.fixture()
        card["fixture"]["id"]=999
        self.assertIsNone(parse_team_form(row,card,"2026-12-21","108","Melbourne Stars Men","T20"))
        row,card=self.fixture()
        self.assertIsNone(parse_team_form(row,card,"2026-01-01","108","Melbourne Stars Men","T20"))

    def test_team_identity_preserves_gender(self):
        self.assertEqual(norm_team("Melbourne Stars Men"),norm_team("Melbourne Stars"))
        self.assertNotEqual(norm_team("Melbourne Stars Men"),norm_team("Melbourne Stars Women"))

if __name__=="__main__":
    unittest.main()
