import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "fetch_cricsheet_histories", ROOT / "scripts" / "fetch_cricsheet_histories.py"
)
collector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collector)


class WomensOdiSourceRoutingTests(unittest.TestCase):
    def setUp(self):
        collector.TARGET_FORMAT = "WODI"
        collector.TARGET_GENDER = "female"
        collector.ARCHIVES = [
            ("Cricsheet Women ODI archive", "odis_female_json.zip"),
            ("All Cricsheet matches (target format filtered)", "all_json.zip"),
        ]

    def test_only_womens_odi_records_pass_format_filter(self):
        self.assertTrue(collector.is_target_format({"match_type": "ODI", "gender": "female"}))
        self.assertFalse(collector.is_target_format({"match_type": "T20I", "gender": "female"}))
        self.assertFalse(collector.is_target_format({"match_type": "ODI", "gender": "male"}))

    def test_h2h_matches_normalize_women_suffix_on_team_names(self):
        payload = {
            "info": {
                "dates": ["2026-01-01"], "match_type": "ODI", "gender": "female",
                "teams": ["West Indies", "Pakistan"],
                "outcome": {"winner": "West Indies", "by": {"runs": 10}},
                "venue": "Windsor Park",
            },
            "innings": [
                {"team": "West Indies", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 20}}]}]},
                {"team": "Pakistan", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 10}}]}]},
            ],
        }
        row = collector.parse_h2h_match(
            payload, "h2h.json", "Cricsheet Women ODI archive",
            "2026-02-01", ["West Indies Women", "Pakistan Women"]
        )
        self.assertIsNotNone(row)
        self.assertIn("West Indies vs Pakistan", row["teams"])

    def test_venue_history_includes_other_formats_and_genders(self):
        payload = {
            "info": {
                "dates": ["2026-01-01"], "match_type": "T20", "gender": "male",
                "teams": ["West Indies", "Pakistan"],
                "outcome": {"winner": "West Indies", "by": {"runs": 10}},
                "venue": "Windsor Park",
            },
            "innings": [
                {"team": "West Indies", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 20}}]}]},
                {"team": "Pakistan", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 10}}]}]},
            ],
        }
        row = collector.parse_ground_match(
            payload, "venue.json", "All Cricsheet matches (target format filtered)",
            "2026-02-01", "Windsor Park"
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["format"], "T20")

    def test_player_history_is_labelled_as_odi_and_uses_womens_archive(self):
        payload = {
            "info": {
                "dates": ["2026-01-01"],
                "match_type": "ODI",
                "gender": "female",
                "teams": ["West Indies", "Pakistan"],
                "players": {
                    "West Indies": ["Hayley Matthews"],
                    "Pakistan": ["Player Example"],
                },
                "event": {"name": "Women's ODI"},
                "venue": "Windsor Park",
            },
            "innings": [
                {
                    "team": "West Indies",
                    "overs": [
                        {
                            "over": 0,
                            "deliveries": [
                                {
                                    "batter": "Hayley Matthews",
                                    "bowler": "Player Example",
                                    "runs": {"batter": 1, "total": 1},
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        records = collector.parse_cricsheet_match(
            payload, "example.json", "Cricsheet Women ODI archive",
            "2026-02-01", {"hayley matthews": "Hayley Matthews"}
        )
        row = records["hayley matthews"]
        self.assertEqual(row["format"], "ODI")
        self.assertIn("odis_female_json.zip", row["source"])
        self.assertEqual(row["opponent"], "Pakistan")


if __name__ == "__main__":
    unittest.main()
