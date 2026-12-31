import unittest

from scripts.fetch_cricsheet_histories import build_same_ground_coverage_index


class CricsheetBBLCoverageTests(unittest.TestCase):
    def test_complete_archive_indexes_each_target_team_before_fixture(self):
        source = "https://cricsheet.org/downloads/bbl_male_json.zip"
        rows = [
            {
                "source": source, "gender": "male", "format": "T20",
                "date": f"2025-01-{day:02d}", "match_id": f"bbl-{day}",
                "teams": "Melbourne Renegades vs Sydney Sixers",
            }
            for day in range(1, 7)
        ]
        rows.extend([
            {
                "source": source, "gender": "male", "format": "T20",
                "date": "2027-01-01", "match_id": "future",
                "teams": "Melbourne Renegades vs Sydney Sixers",
            },
            {
                "source": source, "gender": "female", "format": "T20",
                "date": "2025-02-01", "match_id": "women",
                "teams": "Melbourne Renegades vs Sydney Sixers",
            },
            {
                "source": source, "gender": "male", "format": "ODI",
                "date": "2025-02-02", "match_id": "odi",
                "teams": "Melbourne Renegades vs Sydney Sixers",
            },
        ])
        index = build_same_ground_coverage_index(
            rows,
            ["Melbourne Renegades", "Sydney Sixers"],
            "2026-12-31",
            source,
            archive_json_files=670,
            archive_matches_read=670,
        )
        self.assertTrue(index["complete"])
        self.assertEqual(index["team_appearances_before_fixture"], {
            "Melbourne Renegades": 6,
            "Sydney Sixers": 6,
        })
        self.assertEqual(index["source_url"], source)

    def test_archive_with_unreadable_match_file_cannot_prove_exhaustive_coverage(self):
        source = "https://cricsheet.org/downloads/bbl_male_json.zip"
        rows = [{
            "source": source, "gender": "male", "format": "T20",
            "date": "2025-01-01", "match_id": "bbl-1",
            "teams": "Melbourne Renegades vs Sydney Sixers",
        }]
        index = build_same_ground_coverage_index(
            rows,
            ["Melbourne Renegades", "Sydney Sixers"],
            "2026-12-31",
            source,
            archive_json_files=670,
            archive_matches_read=669,
        )
        self.assertFalse(index["complete"])

    def test_other_sources_do_not_count_as_bbl_exhaustive_coverage(self):
        rows = [{
            "source": "https://example.com/scorecard",
            "gender": "male", "format": "T20", "date": "2025-01-01",
            "match_id": "other-1",
            "teams": "Melbourne Renegades vs Sydney Sixers",
        }]
        index = build_same_ground_coverage_index(
            rows,
            ["Melbourne Renegades", "Sydney Sixers"],
            "2026-12-31",
            "https://cricsheet.org/downloads/bbl_male_json.zip",
            archive_json_files=670,
            archive_matches_read=670,
        )
        self.assertFalse(index["complete"])
        self.assertEqual(index["venue_match_count"], 0)


if __name__ == "__main__":
    unittest.main()
