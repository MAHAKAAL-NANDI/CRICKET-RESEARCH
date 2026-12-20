import unittest
from datetime import datetime, timezone

from scripts.select_next_fixture import candidates_from_feed, normalize_detail, choose_fixture

class FixtureSelectorTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)

    def test_rejects_past_live_completed_and_unpublished(self):
        payload = {"fixtures": [
            {"id": 1, "startDateTime": "2026-12-20T11:00:00Z", "isPublished": True, "gameType": "T20 Domestic"},
            {"id": 2, "startDateTime": "2026-12-20T13:00:00Z", "isPublished": True, "gameType": "T20 Domestic", "isLive": True},
            {"id": 3, "startDateTime": "2026-12-20T14:00:00Z", "isPublished": True, "gameType": "T20 Domestic", "isCompleted": True},
            {"id": 4, "startDateTime": "2026-12-20T15:00:00Z", "isPublished": False, "gameType": "T20 Domestic"},
            {"id": 5, "startDateTime": "2026-12-20T16:00:00Z", "isPublished": True, "gameType": "T20 Domestic"},
        ]}
        self.assertEqual([row["id"] for _, row in candidates_from_feed(payload, self.now)], [5])

    def test_timezone_and_fixture_identity_are_normalized(self):
        fixture = {"id": 99, "startDateTime": "2026-12-20T18:00:00Z", "name": "3rd ODI"}
        detail = {
            "fixture": {"id": 99, "startDateTime": fixture["startDateTime"],
                        "gameType": "Women's One-day internationals",
                        "competition": {"name": "West Indies v Pakistan ODIs 2026 - Women"},
                        "tour": {"name": "Pakistan Women in West Indies"}},
            "homeTeam": {"name": "West Indies Women"},
            "awayTeam": {"name": "Pakistan Women"},
            "venue": {"name": "Windsor Park", "city": "Roseau"},
        }
        result = normalize_detail(fixture, detail, "https://apiv2.cricket.com.au/web/fixtures")
        self.assertEqual(result["date"], "2026-12-20")
        self.assertEqual(result["time"], "23:30 IST")
        self.assertEqual(result["team_1"], "West Indies Women")
        self.assertEqual(result["format"], "ODI")
        self.assertIn("CA:99", result["cricket_australia_match_url"])

    def test_missing_team_or_venue_is_rejected(self):
        fixture = {"id": 1, "startDateTime": "2026-12-20T18:00:00Z"}
        self.assertIsNone(normalize_detail(fixture, {"fixture": {}}, "https://source"))

    def test_selects_earliest_complete_future_fixture(self):
        payload = {"fixtures": [
            {"id": 10, "startDateTime": "2026-12-21T10:00:00Z", "isPublished": True, "gameType": "T20 Domestic"},
            {"id": 11, "startDateTime": "2026-12-20T18:00:00Z", "isPublished": True, "gameType": "T20 Domestic"},
        ]}
        def loader(fid):
            return {"fixture": {"id": int(fid), "startDateTime": "2026-12-20T18:00:00Z",
                                "gameType": "T20 Domestic", "competition": {"name": "Series"},
                                "name": "Match"},
                    "homeTeam": {"name": "A"}, "awayTeam": {"name": "B"},
                    "venue": {"name": "Ground"}}
        result = choose_fixture(payload, self.now, loader)
        self.assertEqual(result["cricket_australia_fixture_id"], "11")

if __name__ == "__main__":
    unittest.main()
