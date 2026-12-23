import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate_squad_preview.py"
SPEC = importlib.util.spec_from_file_location("validate_squad_preview", SCRIPT)
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


def match_record(day, teams="Side A vs Side B", score="160/5 (20.0) vs 155/8 (20.0)"):
    return {
        "date": f"2026-01-{day:02d}",
        "teams": teams,
        "score": score,
        "result": "Side A won by 5 runs",
        "venue": "Example Ground",
        "source": "https://example.com/scorecard",
    }


def form_record(day):
    return {
        "date": f"2026-01-{day:02d}",
        "opponent": "Opponent",
        "score": "160/5 (20.0)",
        "opponent_score": "155/8 (20.0)",
        "result": "Won",
        "source": "https://example.com/scorecard",
    }


class SquadPreviewGlobalGroundPanelTests(unittest.TestCase):
    def setUp(self):
        teams = ["Team A", "Team B"]
        self.data = {
            "h2h_last_5": [
                {**match_record(i), "teams": "Team A vs Team B", "score": f"{150+i}/5 (20.0) vs {140+i}/8 (20.0)"}
                for i in range(1, 6)
            ],
            "venue_last_10_matches": [
                {**match_record(i), "score": f"{150+i}/5 (20.0) vs {140+i}/8 (20.0)"}
                for i in range(1, 11)
            ],
            "same_ground_last_5": {
                "verified": True,
                "matches": [
                    {**match_record(i), "score": f"{150+i}/5 (20.0) vs {140+i}/8 (20.0)"}
                    for i in range(1, 6)
                ],
            },
            "team_last_5": {
                team: [form_record(i) for i in range(1, 6)]
                for team in teams
            },
        }
        self.teams = teams

    def test_global_same_ground_last_five_does_not_require_each_team_to_have_five(self):
        # by_team is intentionally absent: the section is the ground's five
        # latest matches overall, not a five-match sample for each target team.
        VALIDATOR.validate_sections(self.data, self.teams)

    def test_global_same_ground_panel_must_still_have_five_unique_matches(self):
        self.data["same_ground_last_5"]["matches"] = self.data["same_ground_last_5"]["matches"][:4]
        with self.assertRaises(SystemExit):
            VALIDATOR.validate_sections(self.data, self.teams)


if __name__ == "__main__":
    unittest.main()
