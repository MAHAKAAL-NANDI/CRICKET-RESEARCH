import unittest
from datetime import datetime, timezone
import urllib.error
from unittest.mock import MagicMock, patch

from scripts.history_provenance import is_complete_history_provenance, source_name_for_url

from scripts.fetch_cricsheet_histories import (
    build_same_ground_coverage_index,
    fetch_archive,
    fetch_register_rows,
    verified_t20_appearances,
    PEOPLE_REGISTER_URL,
)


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
            archive_latest_match_date="2026-12-20",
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
            archive_latest_match_date="2026-12-20",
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
            archive_latest_match_date="2026-12-20",
        )
        self.assertFalse(index["complete"])
        self.assertEqual(index["venue_match_count"], 0)




    def test_stale_archive_rows_fail_shared_provenance_readiness_gate(self):
        record = {
            "match_id": "bbl-1",
            "source": (
                "https://huggingface.co/datasets/jeyasuryaur/cricket-data-by-cricsheet/"
                "resolve/0fe0db8cfea7d9106367fd850c01484356cf9712/bbl_json/1493281.json"
            ),
            "source_name": (
                "Cricsheet data mirror (Hugging Face; original dataset attributed to Cricsheet)"
            ),
            "date": "2025-12-01",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "source_snapshot_latest_match_date": "2026-01-25",
            "target_match_date": "2027-01-01",
        }
        self.assertFalse(is_complete_history_provenance(record))
        record["target_match_date"] = "2026-02-01"
        self.assertTrue(is_complete_history_provenance(record))

    def test_stale_mirror_snapshot_rows_do_not_count_toward_current_history_readiness(self):
        player = {
            "recent_matches": [{
                "date": "2025-12-01",
                "opponent": "Sydney Sixers",
                "format": "T20",
                "gender": "male",
                "match_id": "bbl-1",
                "source": (
                    "https://huggingface.co/datasets/jeyasuryaur/cricket-data-by-cricsheet/"
                    "resolve/0fe0db8cfea7d9106367fd850c01484356cf9712/bbl_json/1493281.json"
                ),
                "source_snapshot_latest_match_date": "2026-01-25",
                "batting": {"runs": 10},
                "bowling": {"wickets": 0},
            }],
        }
        self.assertEqual(verified_t20_appearances(player, "2027-01-01"), 0)
        self.assertEqual(verified_t20_appearances(player, "2026-02-01"), 1)

    def test_huggingface_cricsheet_mirror_has_explicit_mirror_provenance(self):
        url = (
            "https://huggingface.co/datasets/jeyasuryaur/cricket-data-by-cricsheet/"
            "resolve/0fe0db8cfea7d9106367fd850c01484356cf9712/bbl_json/1493281.json"
        )
        self.assertEqual(
            source_name_for_url(url),
            "Cricsheet data mirror (Hugging Face; original dataset attributed to Cricsheet)",
        )

    def test_stale_bbl_archive_cannot_prove_current_venue_coverage(self):
        source = "https://cricsheet.org/downloads/bbl_male_json.zip"
        rows = [{
            "source": source, "gender": "male", "format": "T20",
            "date": "2025-01-01", "match_id": "bbl-1",
            "teams": "Melbourne Renegades vs Sydney Sixers",
        }]
        index = build_same_ground_coverage_index(
            rows,
            ["Melbourne Renegades", "Sydney Sixers"],
            "2027-01-01",
            source,
            archive_json_files=670,
            archive_matches_read=670,
            archive_latest_match_date="2026-01-25",
        )
        self.assertFalse(index["complete"])
        self.assertFalse(index["freshness_ok"])

    def test_bbl_archive_uses_pinned_mirror_when_official_host_returns_html(self):
        response = type("Response", (), {
            "status": 200,
            "headers": {"get": lambda self, key, default=None: "text/html"},
            "read": lambda self: b"<html>challenge</html>",
            "__enter__": lambda self: self,
            "__exit__": lambda self, *args: False,
        })()
        with patch("scripts.fetch_cricsheet_histories.urllib.request.urlopen", return_value=response):
            with patch(
                "scripts.fetch_cricsheet_histories.fetch_cricsheet_bbl_mirror_archive",
                return_value=b"validated-mirror-zip",
            ) as mirror:
                self.assertEqual(fetch_archive("bbl_male_json.zip"), b"validated-mirror-zip")
                mirror.assert_called_once()


    def test_cricsheet_register_uses_pinned_mirror_when_official_register_is_blocked(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = (
            b"identifier,name,unique_name\nabc123,Michael Archer,Michael Archer\n"
        )
        with patch(
            "scripts.fetch_cricsheet_histories.urllib.request.urlopen",
            side_effect=[urllib.error.URLError("403 blocked"), response],
        ):
            rows = fetch_register_rows(PEOPLE_REGISTER_URL)
        self.assertEqual(rows[0]["identifier"], "abc123")
        self.assertEqual(rows[0]["name"], "Michael Archer")

    def test_non_bbl_archive_does_not_use_bbl_mirror_fallback(self):
        response = type("Response", (), {
            "status": 200,
            "headers": {"get": lambda self, key, default=None: "text/html"},
            "read": lambda self: b"<html>challenge</html>",
            "__enter__": lambda self: self,
            "__exit__": lambda self, *args: False,
        })()
        with patch("scripts.fetch_cricsheet_histories.urllib.request.urlopen", return_value=response):
            with patch(
                "scripts.fetch_cricsheet_histories.fetch_cricsheet_bbl_mirror_archive"
            ) as mirror:
                with self.assertRaises(RuntimeError):
                    fetch_archive("all_json.zip")
                mirror.assert_not_called()


if __name__ == "__main__":
    unittest.main()
