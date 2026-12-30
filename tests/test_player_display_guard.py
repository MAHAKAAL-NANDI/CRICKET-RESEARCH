import unittest

from scripts.validate_research_ready import validate_player_display_fields


class PlayerDisplayGuardTests(unittest.TestCase):
    def test_accepts_figures_and_explicit_nonparticipation(self):
        cases = [
            {"batting": {"runs": 0}, "bowling": {"wickets": 0, "runs": 9}},
            {"batting": {"status": "did_not_bat"}, "bowling": {"status": "did_not_bowl"}},
            {"batting": {"runs": 12}, "bowling": {"status": "did_not_bowl"}},
            {"batting": {"status": "did_not_bat"}, "bowling": {"wickets": 1, "runs": 20}},
        ]
        for record in cases:
            with self.subTest(record=record):
                valid, reason = validate_player_display_fields(record, "Player")
                self.assertTrue(valid, reason)

    def test_rejects_blank_batting_display(self):
        valid, reason = validate_player_display_fields(
            {"batting": {"status": "played"}, "bowling": {"status": "did_not_bowl"}},
            "Player",
        )
        self.assertFalse(valid)
        self.assertIn("batting cell would render blank", reason)

    def test_rejects_blank_bowling_display(self):
        valid, reason = validate_player_display_fields(
            {"batting": {"runs": 15}, "bowling": {"status": "played"}},
            "Player",
        )
        self.assertFalse(valid)
        self.assertIn("bowling cell would render blank", reason)

    def test_rejects_missing_batting_or_bowling_dictionaries(self):
        for record in (
            {"batting": {}, "bowling": {"status": "did_not_bowl"}},
            {"batting": {"runs": 15}, "bowling": {}},
        ):
            with self.subTest(record=record):
                valid, _ = validate_player_display_fields(record, "Player")
                self.assertFalse(valid)


if __name__ == "__main__":
    unittest.main()
