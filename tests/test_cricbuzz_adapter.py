import unittest
from scripts.poll_cricbuzz_dismissals import bind_live_snapshot, extract_status, is_live_status, scorecard_teams


class CricbuzzAdapterTests(unittest.TestCase):
    def test_live_snapshot_is_bound_to_exact_match_id(self):
        research = {"live_state": {"dismissed_players": ["Batter A"]}}
        state = bind_live_snapshot(research, "123456")
        self.assertEqual(state["match_id"], "123456")
        self.assertEqual(state["match_status"], "live")
        self.assertEqual(state["dismissed_players"], ["Batter A"])

    def test_live_status_is_required(self):
        self.assertTrue(is_live_status("In Progress"))
        self.assertTrue(is_live_status("Live"))
        self.assertFalse(is_live_status("Complete"))
        self.assertFalse(is_live_status(""))

    def test_extracts_status_from_match_header(self):
        self.assertEqual(
            extract_status({"matchHeader": {"state": "In Progress"}}),
            "In Progress",
        )

    def test_only_explicit_dismissal_descriptions_are_out(self):
        payload = {
            "scoreCard": [{
                "batTeamDetails": {
                    "batTeamName": "Example XI",
                    "batsmenData": {
                        "1": {"batName": "Batter A", "outDesc": "c Keeper b Bowler"},
                        "2": {"batName": "Batter B", "outDesc": ""},
                        "3": {"batName": "Batter C", "outDesc": "not out"},
                        "4": {"batName": "Batter D", "outDesc": "retired hurt"},
                        "5": {"batName": "Batter E", "outDesc": "retired hurt", "isOut": True},
                    },
                }
            }]
        }
        teams = scorecard_teams(payload)
        self.assertEqual(teams, [{
            "name": "Example XI",
            "players": [{"name": "Batter A", "status": "out"}],
        }])

    def test_unexpected_scorecard_shape_fails_closed(self):
        with self.assertRaises(RuntimeError):
            scorecard_teams({"scoreCard": "unexpected"})


if __name__ == "__main__":
    unittest.main()
