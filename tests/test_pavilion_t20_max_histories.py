import unittest

from scripts.fetch_pavilion_t20_max_histories import parse_scorecard, t20_max_row


class PavilionT20MaxHistoryTests(unittest.TestCase):
    def card(self):
        return {
            "header": {
                "matchId": "abc-123",
                "matchType": "T20",
                "date": "2026-09-03T08:30:00.000Z",
                "grade": "KFC T20 Max - Men",
                "venue": "Ivor Marsden Memorial Park",
                "resultText": "Ipswich won by 51 runs",
            },
            "lineups": [
                {"teamId": "a", "teamName": "Ipswich KFC T20 Max",
                 "players": [{"playerId": "p1", "playerName": "Example Player"}]},
                {"teamId": "b", "teamName": "Toombul KFC T20 Max",
                 "players": [{"playerId": "p2", "playerName": "Opponent"}]},
            ],
            "innings": [
                {
                    "batting": [{"playerId": "p1", "runs": 3, "balls": 6, "fours": 0,
                                 "sixes": 0, "strikeRate": 50, "dismissalText": "Bowled"}],
                    "didNotBat": [],
                    "bowling": [{"playerId": "p1", "overs": "4", "maidens": 1,
                                 "runs": 16, "wickets": 4, "economy": 4}],
                }
            ],
        }

    def test_accepts_mens_t20_max_match_and_extracts_batting_bowling(self):
        row = parse_scorecard(self.card(), "p1", "Example Player")
        self.assertEqual(row["match_id"], "pavilion_tdcc_abc-123")
        self.assertEqual(row["batting"]["runs"], 3)
        self.assertEqual(row["bowling"]["wickets"], 4)
        self.assertTrue(row["source"].startswith("https://"))

    def test_records_explicit_did_not_bat_and_did_not_bowl(self):
        card = self.card()
        card["innings"][0]["batting"] = []
        card["innings"][0]["didNotBat"] = [{"playerId": "p1", "playerName": "Example Player"}]
        card["innings"][0]["bowling"] = []
        row = parse_scorecard(card, "p1", "Example Player")
        self.assertEqual(row["batting"], {"status": "did_not_bat"})
        self.assertEqual(row["bowling"], {"status": "did_not_bowl"})

    def test_rejects_womens_and_non_t20_max_rows(self):
        self.assertFalse(t20_max_row({"matchType": "T20", "grade": "KFC T20 Max - Women", "matchId": "x"}))
        self.assertFalse(t20_max_row({"matchType": "One Day", "grade": "KFC T20 Max - Men", "matchId": "x"}))
        card = self.card()
        card["header"]["grade"] = "KFC T20 Max - Women"
        self.assertIsNone(parse_scorecard(card, "p1", "Example Player"))

    def test_rejects_player_not_in_verified_lineup(self):
        self.assertIsNone(parse_scorecard(self.card(), "missing", "Example Player"))


if __name__ == "__main__":
    unittest.main()
