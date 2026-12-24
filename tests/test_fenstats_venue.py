import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "fetch_fenstats_venue", Path(__file__).resolve().parents[1] / "scripts" / "fetch_fenstats_venue.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FenStatsVenueTests(unittest.TestCase):
    def test_junction_oval_uses_canonical_melbourne_slug(self):
        self.assertEqual(
            MODULE.venue_url("Junction Oval, Melbourne, Australia"),
            "https://fenstats.in/venue/junction-oval-melbourne",
        )

    def test_t20_family_records_include_any_gender(self):
        row = {
            "format": "WT20",
            "venue": "Junction Oval, Melbourne",
            "teams": "Stars Women vs Renegades Women",
            "competition": "Women's Big Bash League",
            "score": "160/5 (20.0) vs 159/7 (20.0)",
        }
        self.assertTrue(MODULE.is_exact_ground_t20(row, "Junction Oval, Melbourne, Australia"))

    def test_overs_filter_rejects_innings_beyond_twenty_overs(self):
        self.assertFalse(MODULE.innings_within_t20_limit("200/4 (21.0) vs 100/3 (18.0)"))

    def test_overs_filter_accepts_regulation_t20_scorecard(self):
        self.assertTrue(MODULE.innings_within_t20_limit("160/5 (20.0) vs 159/7 (19.5)"))


if __name__ == "__main__":
    unittest.main()
