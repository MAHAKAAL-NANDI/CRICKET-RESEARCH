import json
import unittest
from pathlib import Path

from scripts.apply_jb_marks_womens_venue_evidence import EVIDENCE_PATH, apply_evidence


class JBMarksWomensVenueEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))

    def fixture_data(self):
        return {
            "target_match": {
                "team_1": "South Africa Women",
                "team_2": "India Women",
                "date": "2026-12-30",
                "venue": "NWC Oval (Senwes Park / JB Marks Oval), Potchefstroom, South Africa",
                "format": "Women's T20I",
            }
        }

    def test_applies_ten_verified_womens_ground_scorecards_and_derived_metrics(self):
        data = self.fixture_data()
        self.assertTrue(apply_evidence(data, self.evidence))
        self.assertEqual(len(data["venue_last_10_matches"]), 10)
        self.assertEqual(
            [row["date"] for row in data["venue_last_10_matches"]],
            sorted((row["date"] for row in data["venue_last_10_matches"]), reverse=True),
        )
        self.assertTrue(all(row["gender"] == "female" for row in data["venue_last_10_matches"]))
        self.assertTrue(all(row["format"] in {"T20", "T20I", "IT20"} for row in data["venue_last_10_matches"]))
        self.assertEqual(data["ground_stats"], {
            "sample_size": 10,
            "average_first_innings": 141.2,
            "average_second_innings": 118.5,
            "highest_innings": 192,
            "lowest_completed_innings": 72,
            "highest_successful_chase": 185,
            "lowest_successful_defence": 128,
        })

    def test_same_ground_coverage_reconciles_to_five_and_two_prior_appearances(self):
        data = self.fixture_data()
        apply_evidence(data, self.evidence)
        same = data["same_ground_last_5"]
        self.assertIs(same["verified"], True)
        self.assertIs(same["coverage_complete"], True)
        self.assertEqual(same["coverage_by_team"], {
            "South Africa Women": 5,
            "India Women": 2,
        })
        self.assertEqual(len(same["by_team"]["South Africa Women"]), 5)
        self.assertEqual(len(same["by_team"]["India Women"]), 2)
        self.assertTrue(all(row["team"] == "South Africa Women" for row in same["by_team"]["South Africa Women"]))
        self.assertTrue(all(row["team"] == "India Women" for row in same["by_team"]["India Women"]))

    def test_workflow_applies_ground_evidence_before_collector_early_stop(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "build-report.yml").read_text(encoding="utf-8")
        self.assertLess(
            workflow.index("Apply cross-verified JB Marks women's T20 venue history"),
            workflow.index("Run independent section collectors"),
        )
        self.assertIn("cancel-in-progress: false", workflow)

    def test_does_not_apply_fixture_specific_evidence_to_another_match(self):
        data = self.fixture_data()
        data["target_match"]["date"] = "2027-01-01"
        self.assertFalse(apply_evidence(data, self.evidence))
        self.assertNotIn("venue_last_10_matches", data)


if __name__ == "__main__":
    unittest.main()
