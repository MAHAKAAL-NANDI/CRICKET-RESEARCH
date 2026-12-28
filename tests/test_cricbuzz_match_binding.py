import unittest

from scripts.poll_cricbuzz_dismissals import (
    extract_team_names,
    fixture_matches_payload,
    is_terminal_status,
)


class CricbuzzFixtureBindingTests(unittest.TestCase):
    def test_exact_target_teams_bind_the_match_id(self):
        match = {"team_1": "Abu Dhabi Knight Riders", "team_2": "Gulf Giants"}
        payload = {"matchHeader": {
            "team1": {"name": "Abu Dhabi Knight Riders"},
            "team2": {"name": "Gulf Giants"},
        }}
        self.assertEqual(
            extract_team_names(payload),
            {"abu dhabi knight riders", "gulf giants"},
        )
        self.assertTrue(fixture_matches_payload(match, payload))

    def test_wrong_opponent_is_rejected(self):
        match = {"team_1": "Abu Dhabi Knight Riders", "team_2": "Gulf Giants"}
        payload = {"matchHeader": {
            "team1": {"name": "Abu Dhabi Knight Riders"},
            "team2": {"name": "Dubai Capitals"},
        }}
        self.assertFalse(fixture_matches_payload(match, payload))

    def test_missing_team_names_are_rejected(self):
        match = {"team_1": "Abu Dhabi Knight Riders", "team_2": "Gulf Giants"}
        self.assertFalse(fixture_matches_payload(match, {"matchHeader": {}}))

    def test_only_explicit_terminal_statuses_are_accepted(self):
        self.assertTrue(is_terminal_status("Complete"))
        self.assertTrue(is_terminal_status("Match tied"))
        self.assertFalse(is_terminal_status("Result pending"))
        self.assertFalse(is_terminal_status("Live - Day 4"))


if __name__ == "__main__":
    unittest.main()
