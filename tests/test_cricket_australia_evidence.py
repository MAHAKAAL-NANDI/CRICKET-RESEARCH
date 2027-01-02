import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.fetch_cricket_australia_histories import parse
from scripts.history_verification import verify_record


class CricketAustraliaEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = {
            "id": 101,
            "startDateTime": "2026-12-20T08:00:00Z",
            "homeTeamId": 1,
            "awayTeamId": 2,
            "homeTeam": "Home Team",
            "awayTeam": "Away Team",
            "competitionName": "Big Bash League",
            "venueName": "Test Ground",
        }
        self.card = {
            "fixture": {
                "id": 101,
                "innings": [{
                    "battingTeamId": 1,
                    "bowlingTeamId": 2,
                    "batsmen": [{"playerId": 11, "runsScored": 24, "ballsFaced": 12}],
                    "bowlers": [],
                }],
            },
            "players": [{"id": 11, "displayName": "Test Player", "teamId": 1}],
        }
        self.wanted = {"test player": "Test Player"}
        self.raw = b'{"fixture":{"id":101},"players":[{"id":11,"displayName":"Test Player"}]}'
        self.url = "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=101"

    def test_parsed_row_has_hash_of_exact_fetched_response(self):
        rows = parse(
            self.fixture, self.card, self.wanted, "2027-01-02",
            self.raw, self.url, "2027-01-02T00:00:00+00:00",
        )
        row = rows["test player"]
        self.assertEqual(row["verification"]["content_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(row["verification"]["content_base64"], __import__("base64").b64encode(self.raw).decode())
        self.assertTrue(verify_record(row, "Test Player")[0])

    def test_parse_without_raw_bytes_never_marks_row_verified(self):
        rows = parse(self.fixture, self.card, self.wanted, "2027-01-02")
        self.assertIn("test player", rows)
        self.assertNotIn("verification", rows["test player"])


if __name__ == "__main__":
    unittest.main()
