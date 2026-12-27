import unittest
from scripts.google_it.end_to_end_gate import evaluate_report

class GoogleItEndToEndGateTests(unittest.TestCase):
    def test_empty_research_fails_every_section_and_never_allows_telegram(self):
        result = evaluate_report({}, {"target_match": {"team_1":"A", "team_2":"B"}})
        self.assertEqual(result["status"], "incomplete")
        self.assertIn("published_squads", result["missing_sections"])
        self.assertIn("player_histories", result["missing_sections"])
        self.assertFalse(result["telegram_allowed"])

    def test_gate_requires_numeric_venue_metrics(self):
        research = {"ground_stats": {
            "average_first_innings": "180",
            "average_second_innings": 170,
            "highest_completed_innings": 220,
            "lowest_completed_innings": 90,
            "highest_successful_chase": 190,
            "lowest_successful_defence": 120,
        }}
        result = evaluate_report(research, {"target_match":{"team_1":"A","team_2":"B"}})
        self.assertFalse(result["section_status"]["venue_metrics"])
        self.assertIn("venue_metrics", result["missing_sections"])

    def test_squad_candidates_are_not_complete_verified(self):
        research = {"published_squads": {
            "A":{"players":["p"]*15,"verified":False},
            "B":{"players":["q"]*15,"verified":False},
        }}
        result = evaluate_report(research, {"target_match":{"team_1":"A","team_2":"B"}})
        self.assertFalse(result["section_status"]["published_squads"])
        self.assertFalse(result["section_status"]["player_histories"])

if __name__ == "__main__":
    unittest.main()
