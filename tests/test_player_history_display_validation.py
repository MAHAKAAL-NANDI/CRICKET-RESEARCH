import unittest

from scripts.validate_research_ready import validate_player_display_fields


class PlayerHistoryDisplayValidationTests(unittest.TestCase):
    def record(self, batting, bowling):
        return {"batting": batting, "bowling": bowling}

    def test_accepts_figures_for_both_panels(self):
        valid, reason = validate_player_display_fields(
            self.record({"runs": 12, "balls": 9}, {"wickets": 2, "runs": 18})
        )
        self.assertTrue(valid, reason)

    def test_accepts_explicit_did_not_bat_and_did_not_bowl(self):
        valid, reason = validate_player_display_fields(
            self.record({"status": "did_not_bat"}, {"status": "did_not_bowl"})
        )
        self.assertTrue(valid, reason)

    def test_rejects_nonempty_batting_dict_that_would_render_blank(self):
        valid, reason = validate_player_display_fields(
            self.record({"status": "played"}, {"wickets": 0, "runs": 7}), "Player A"
        )
        self.assertFalse(valid)
        self.assertIn("batting cell would render blank", reason)

    def test_rejects_nonempty_bowling_dict_that_would_render_blank(self):
        valid, reason = validate_player_display_fields(
            self.record({"runs": 0}, {"status": "played"}), "Player B"
        )
        self.assertFalse(valid)
        self.assertIn("bowling cell would render blank", reason)

    def test_rejects_missing_batting_or_bowling_dictionary(self):
        self.assertFalse(validate_player_display_fields(self.record({}, {"wickets": 1}))[0])
        self.assertFalse(validate_player_display_fields(self.record({"runs": 8}, {}))[0])


if __name__ == "__main__":
    unittest.main()
