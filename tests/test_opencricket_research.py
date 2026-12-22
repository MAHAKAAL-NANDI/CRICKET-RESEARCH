import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch_opencricket_research import (
    format_ok, normalize_match, section_key, to_team_form, unique_merge,
)


class OpenCricketResearchTests(unittest.TestCase):
    def sample(self):
        return {
            "id": "match_cs_12345",
            "date": "2026-11-01",
            "format": "T20",
            "gender": "male",
            "teams": [
                {"id": "team_a", "name": "India"},
                {"id": "team_b", "name": "Sri Lanka"},
            ],
            "innings": [
                {"team_id": "team_a", "runs": 180, "wickets": 5, "overs": "20", "super_over": False},
                {"team_id": "team_b", "runs": 175, "wickets": 8, "overs": "20", "super_over": False},
            ],
            "venue": {"name": "Niranjan Shah Stadium", "city": "Rajkot"},
            "winner_id": "team_a",
            "result": "India won by 5 runs",
            "source": "Cricsheet",
        }

    def test_format_aliases_t20i_to_t20(self):
        self.assertTrue(format_ok("T20", "T20I"))
        self.assertFalse(format_ok("ODI", "T20I"))

    def test_normalize_requires_exact_gender_and_both_innings(self):
        row = self.sample()
        item = normalize_match(row, {"source": "Cricsheet", "source_url": "https://cricsheet.org"}, "T20", "male")
        self.assertEqual(item["score"], "180/5 (20) vs 175/8 (20)")
        self.assertEqual(item["venue"], "Niranjan Shah Stadium")
        self.assertTrue(item["source"].startswith("https://"))
        row["gender"] = "female"
        self.assertIsNone(normalize_match(row, {}, "T20", "male"))

    def test_normalize_rejects_missing_second_innings(self):
        row = self.sample()
        row["innings"] = row["innings"][:1]
        self.assertIsNone(normalize_match(row, {}, "T20", "male"))

    def test_section_key_uses_both_innings_totals_not_wickets(self):
        row = {
            "date": "2026-11-01",
            "teams": "India vs Sri Lanka",
            "score": "180/5 (20) vs 175/8 (20)",
        }
        self.assertEqual(section_key(row), ("2026-11-01", ("india", "sri lanka"), ("175", "180")))

    def test_team_form_is_team_relative(self):
        item = normalize_match(self.sample(), {}, "T20", "male")
        form = to_team_form(item, "Sri Lanka")
        self.assertEqual(form["opponent"], "India")
        self.assertEqual(form["score"], "175/8 (20)")
        self.assertEqual(form["result"], "Lost")

    def test_merge_deduplicates_and_keeps_newest(self):
        rows = [
            {"date": "2026-11-01", "opponent": "Sri Lanka", "source": "https://a.example/m1"},
            {"date": "2026-11-01", "opponent": "Sri Lanka", "source": "https://b.example/m1"},
            {"date": "2026-10-01", "opponent": "Australia", "source": "https://a.example/m2"},
        ]
        merged = unique_merge(rows[:1], rows[1:], 5,
                              lambda r: (r["date"], r["opponent"].casefold()))
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["date"], "2026-11-01")
        self.assertIn("sources", merged[0])


if __name__ == "__main__":
    unittest.main()
