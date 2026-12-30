import unittest

from scripts.validate_research_ready import secure_source, validate_player_display_fields


class PlayerHistoryDisplayValidationTests(unittest.TestCase):
    def test_accepts_explicit_figures_and_nonparticipation_statuses(self):
        valid, reason = validate_player_display_fields(
            {"batting": {"runs": 0}, "bowling": {"status": "did_not_bowl"}}, "Player A"
        )
        self.assertTrue(valid, reason)
        valid, reason = validate_player_display_fields(
            {"batting": {"status": "did_not_bat"}, "bowling": {"wickets": 0, "runs": 12}}, "Player B"
        )
        self.assertTrue(valid, reason)

    def test_rejects_nonempty_batting_or_bowling_dict_that_would_render_blank(self):
        valid, reason = validate_player_display_fields(
            {"batting": {"status": "played"}, "bowling": {"status": "did_not_bowl"}}, "Player C"
        )
        self.assertFalse(valid)
        self.assertIn("batting cell would render blank", reason)
        valid, reason = validate_player_display_fields(
            {"batting": {"runs": 10}, "bowling": {"status": "played"}}, "Player D"
        )
        self.assertFalse(valid)
        self.assertIn("bowling cell would render blank", reason)

    def test_secure_source_requires_well_formed_https(self):
        self.assertTrue(secure_source({"source": "https://www.icc-cricket.com/matches/123"}))
        for value in ("https://", "https:///path", "http://example.com", "https://user:pass@example.com", "https://example.com/a b", "https://example.com:99999", None):
            with self.subTest(value=value):
                self.assertFalse(secure_source({"source": value}))


if __name__ == "__main__":
    unittest.main()
