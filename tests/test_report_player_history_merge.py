import unittest

from scripts.build_report import unique_recent_matches


class ReportPlayerHistoryMergeTests(unittest.TestCase):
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
