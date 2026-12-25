import unittest
from unittest.mock import patch

from scripts import fetch_cricketdatabase_histories as adapter


class CricketDatabaseHistoryTests(unittest.TestCase):
    def test_exact_player_name_resolution_and_record_merge(self):
        def fake_request(path, key):
            if path.startswith("/players?"):
                return {"data": [{"player": "f-oon", "name": "Fergus O Neill", "matches": 18}]}
            # Each mocked endpoint returns only the requested format. The API's
            # T20I response is empty for this T20-only fixture.
            if "format=t20i" in path:
                return {"data": []}
            if "/innings?" in path:
                return {"data": [{
                    "match": "2026-01-01-team-a-v-team-b", "date": "2026-01-01",
                    "format": "t20", "opponent": "Team B", "runs": 23, "balls": 17,
                    "fours": 2, "sixes": 1, "out": True
                }]}
            if "/bowling?" in path:
                return {"data": [{
                    "match": "2026-01-01-team-a-v-team-b", "date": "2026-01-01",
                    "format": "t20", "opponent": "Team B", "overs": "2.3",
                    "maidens": 0, "runs": 19, "wickets": 1
                }]}
            return {"data": []}

        with patch.object(adapter, "request_json", side_effect=fake_request):
            records = adapter.collect_player({"name": "Fergus O Neill"}, "dummy-key", "2026-12-26")

        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["match_id"], "cricketdatabase:2026-01-01-team-a-v-team-b")
        self.assertEqual(record["batting"]["runs"], 23)
        self.assertEqual(record["batting"]["balls"], 17)
        self.assertEqual(record["bowling"]["overs"], "2.3")
        self.assertEqual(record["bowling"]["wickets"], 1)
        self.assertTrue(record["source"].startswith("https://api.cricketdatabase.com/"))

    def test_rejects_non_exact_player_search_match(self):
        with patch.object(adapter, "request_json", return_value={
            "data": [{"player": "f-oon", "name": "F O'Neill", "matches": 18}]
        }):
            self.assertIsNone(adapter.resolve_player("Fergus O Neill", "dummy-key"))

    def test_overs_conversion_uses_cricket_ball_not_decimal_math(self):
        self.assertEqual(adapter.to_overs_balls("2.3"), 15)
        self.assertEqual(adapter.overs_text(15), "2.3")


if __name__ == "__main__":
    unittest.main()
