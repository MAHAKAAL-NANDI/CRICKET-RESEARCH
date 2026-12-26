import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import mark_nzc_archive_career_coverage as marker


class MarkNZCArchiveCareerCoverageTests(unittest.TestCase):
    def test_marks_zero_t20_career_only_with_fixture_bound_cricsheet_check(self):
        key = "Otago Volts|Canterbury Kings|2026-12-27"
        player = {
            "name": "Tom Jones",
            "recent_matches": [],
            "nzc_archive_profile_url": "https://archive.blackcaps.co.nz/Players/2444/2444915/2444915.html",
            "nzc_archive_t20_match_list_url": None,
            "nzc_archive_t20_appearances": 0,
            "history_sources_checked": ["NZC official player career archive"],
        }
        payload = {
            "target_match": {"team_1": "Otago Volts", "team_2": "Canterbury Kings", "date": "2026-12-27"},
            "cricsheet_history_target_key": key,
            "cricsheet_history_checked_at": "2026-12-26T12:00:00+00:00",
            "teams": [{"name": "Otago Volts", "players": [player]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "research.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with patch.object(marker, "DATA", path):
                self.assertEqual(marker.main(), 0)
            saved = json.loads(path.read_text(encoding="utf-8"))
        result = saved["teams"][0]["players"][0]
        self.assertEqual(result["history_status"], "no_prior_appearances_confirmed")
        self.assertEqual(result["history_career_coverage"]["career_t20_appearances"], 0)
        self.assertEqual(len(result["history_career_coverage"]["evidence"]), 2)

    def test_does_not_certify_zero_without_a_current_independent_archive_check(self):
        key = "Otago Volts|Canterbury Kings|2026-12-27"
        player = {
            "name": "Tom Jones",
            "recent_matches": [],
            "nzc_archive_profile_url": "https://archive.blackcaps.co.nz/Players/2444/2444915/2444915.html",
            "nzc_archive_t20_match_list_url": None,
            "nzc_archive_t20_appearances": 0,
        }
        payload = {
            "target_match": {"team_1": "Otago Volts", "team_2": "Canterbury Kings", "date": "2026-12-27"},
            "cricsheet_history_target_key": "wrong-fixture",
            "cricsheet_history_checked_at": "2026-12-26T12:00:00+00:00",
            "teams": [{"name": "Otago Volts", "players": [player]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "research.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with patch.object(marker, "DATA", path):
                self.assertEqual(marker.main(), 0)
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertNotIn("history_career_coverage", saved["teams"][0]["players"][0])


if __name__ == "__main__":
    unittest.main()
