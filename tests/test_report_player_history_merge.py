import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from scripts.build_report import parse_fixture_kickoff, unique_recent_matches


class ReportPlayerHistoryMergeTests(unittest.TestCase):
    def test_fixture_kickoff_parses_12_hour_time_correctly(self):
        start = parse_fixture_kickoff({"date": "2026-12-28", "time": "1:45 PM IST"})
        self.assertEqual((start.hour, start.minute), (13, 45))

    def test_fixture_kickoff_parses_24_hour_time_correctly(self):
        start = parse_fixture_kickoff({"date": "2026-12-28", "time": "13:45"})
        self.assertEqual((start.hour, start.minute), (13, 45))

    def test_distinct_t20_formats_on_same_date_and_opponent_are_preserved(self):
        rows = [
            {"date": "2026-01-01", "opponent": "Opponent", "format": "T20",
             "batting": {"runs": 35}, "bowling": {}},
            {"date": "2026-01-01", "opponent": "Opponent", "format": "T20I",
             "batting": {"runs": 12}, "bowling": {}},
        ]
        result = unique_recent_matches(rows)
        self.assertEqual(len(result), 2)
        self.assertEqual({row["format"] for row in result}, {"T20", "T20I"})

    def test_duplicate_provider_rows_merge_batting_and_bowling_details(self):
        rows = [
            {"date": "2026-01-01", "opponent": "Opponent", "format": "T20",
             "batting": {"runs": 35}, "bowling": {}},
            {"date": "2026-01-01", "opponent": "Opponent", "format": "T20",
             "batting": {}, "bowling": {"wickets": 2}},
        ]
        result = unique_recent_matches(rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["batting"]["runs"], 35)
        self.assertEqual(result[0]["bowling"]["wickets"], 2)


if __name__ == "__main__":
    unittest.main()
