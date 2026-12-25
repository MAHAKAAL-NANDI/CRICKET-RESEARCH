import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import calculate_venue_sample_stats
from persist_research_data import merge
from validate_research_ready import validate_ground_stats


class GroundStatsPersistenceTests(unittest.TestCase):
    def venue_records(self):
        scores = [
            ("147/9 (20.0) vs 140/8 (20.0)", "Team A won by 7 runs"),
            ("220/3 (20.0) vs 180/7 (20.0)", "Team A won by 40 runs"),
            ("170/6 (20.0) vs 198/2 (19.0)", "Team B won by 8 wickets"),
            ("134 (19.4) vs 140/8 (18.2)", "Team B won by 2 wickets"),
            ("160/5 (20.0) vs 150/8 (20.0)", "Team A won by 10 runs"),
            ("155/4 (20.0) vs 156/6 (19.1)", "Team B won by 4 wickets"),
            ("175/6 (20.0) vs 160/9 (20.0)", "Team A won by 15 runs"),
            ("168/7 (20.0) vs 169/5 (19.3)", "Team B won by 5 wickets"),
            ("180/4 (20.0) vs 178/8 (20.0)", "Team A won by 2 runs"),
            ("190/6 (20.0) vs 170/9 (20.0)", "Team A won by 20 runs"),
        ]
        return [
            {
                "date": f"2026-12-{index:02d}",
                "teams": "Team A vs Team B",
                "score": score,
                "result": result,
                "venue": "Test Ground",
                "source": "https://scores.example/match",
            }
            for index, (score, result) in enumerate(scores, 1)
        ]

    def seeded_data(self):
        return {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-20"},
            "venue_last_10_matches": self.venue_records(),
            "ground_stats": {
                "sample_size": 10,
                "average_first_innings": 154.5,
                "average_second_innings": 149.5,
                "highest_innings": "220/3",
                "lowest_completed_innings": "134",
                "highest_successful_chase": "198/2",
                "lowest_successful_defence": "147/9",
                "note": "Seeded display values from an earlier report.",
            },
        }

    def calculate_from_seed(self, directory):
        data_path = Path(directory) / "research.json"
        output_path = Path(directory) / "venue_last10_stats.json"
        base = self.seeded_data()
        data_path.write_text(json.dumps(base), encoding="utf-8")
        with patch.object(calculate_venue_sample_stats, "DATA", data_path), patch.object(
            calculate_venue_sample_stats, "OUT", output_path
        ):
            calculate_venue_sample_stats.main()
        return base, json.loads(data_path.read_text(encoding="utf-8"))

    def test_seeded_score_strings_are_recalculated_as_numeric_canonical_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, calculated = self.calculate_from_seed(tmp)
        stats = calculated["ground_stats"]
        self.assertEqual(stats["highest_innings"], 220)
        self.assertEqual(stats["lowest_completed_innings"], 134)
        self.assertEqual(stats["highest_successful_chase"], 198)
        self.assertEqual(stats["lowest_successful_defence"], 147)
        self.assertEqual(stats["display"], {
            "highest_innings": "220/3",
            "lowest_completed_innings": "134",
            "highest_successful_chase": "198/2",
            "lowest_successful_defence": "147/9",
        })
        self.assertTrue(validate_ground_stats(calculated["venue_last_10_matches"], stats)[0])

    def test_recalculated_ground_stats_survive_three_way_persistence_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, calculated = self.calculate_from_seed(tmp)
        merged = merge(base, calculated, base)
        self.assertEqual(merged["ground_stats"], calculated["ground_stats"])
        self.assertIsInstance(merged["ground_stats"]["highest_innings"], int)
        self.assertEqual(merged["ground_stats"]["display"]["highest_innings"], "220/3")

    def test_validator_rejects_display_values_that_disagree_with_scorecards(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, calculated = self.calculate_from_seed(tmp)
        stats = calculated["ground_stats"]
        stats["display"]["highest_innings"] = "219/3"
        valid, reason = validate_ground_stats(calculated["venue_last_10_matches"], stats)
        self.assertFalse(valid)
        self.assertIn("display field highest_innings", reason)

    def test_committed_seed_uses_numeric_canonical_values_and_separate_display_fields(self):
        seeded = json.loads((ROOT / "data" / "research.json").read_text(encoding="utf-8"))
        stats = seeded["ground_stats"]
        for key in (
            "highest_innings",
            "lowest_completed_innings",
            "highest_successful_chase",
            "lowest_successful_defence",
        ):
            self.assertIsInstance(stats[key], (int, float))
        self.assertEqual(stats["display"]["highest_innings"], "220/3")
        self.assertEqual(stats["display"]["highest_successful_chase"], "198/2")

    def test_delivery_recalculates_before_validation_and_persistence(self):
        workflow = (ROOT / ".github" / "workflows" / "build-report.yml").read_text(encoding="utf-8")
        calculate = workflow.index("python scripts/calculate_venue_sample_stats.py")
        validate = workflow.index("python scripts/validate_research_ready.py")
        persist = workflow.index("python scripts/persist_research_data.py")
        self.assertLess(calculate, validate)
        self.assertLess(validate, persist)

    def test_both_report_renderers_read_separate_display_fields(self):
        image_renderer = (ROOT / "scripts" / "render_template_image.py").read_text(encoding="utf-8")
        excel_renderer = (ROOT / "scripts" / "build_report.py").read_text(encoding="utf-8")
        self.assertIn('display.get("highest_innings"', image_renderer)
        self.assertIn('display.get("highest_innings"', excel_renderer)


if __name__ == "__main__":
    unittest.main()
