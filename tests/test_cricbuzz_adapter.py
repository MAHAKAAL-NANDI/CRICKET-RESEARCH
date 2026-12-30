import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.poll_cricbuzz_dismissals import (
    bind_live_snapshot, cricket_australia_scorecard_teams, extract_status,
    is_live_status, scorecard_teams, write_skipped_outputs,
)


class CricbuzzAdapterTests(unittest.TestCase):
    def test_xi_pending_outputs_are_valid_github_step_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "github_output"
            write_skipped_outputs(str(output_path))
            content = output_path.read_text(encoding="utf-8")
        self.assertEqual(content.splitlines(), [
            "newly_out=[]",
            "snapshot_changed=false",
        ])
        self.assertEqual(json.loads(content.splitlines()[0].split("=", 1)[1]), [])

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

    def test_wicket_total_is_checked_per_innings_not_team_cumulative(self):
        def innings(names, wickets):
            return {
                "batTeamDetails": {
                    "batTeamName": "Example XI",
                    "batsmenData": {
                        str(index): {"batName": name, "outDesc": "c Keeper b Bowler"}
                        for index, name in enumerate(names, 1)
                    },
                },
                "scoreDetails": {"wickets": wickets},
            }

        payload = {
            "scoreCard": [
                innings(["Player A", "Player B", "Player C", "Player D", "Player E"], 5),
                innings(["Player F", "Player G"], 2),
            ]
        }
        teams = scorecard_teams(payload)
        self.assertEqual(len(teams), 1)
        self.assertEqual(len(teams[0]["players"]), 7)
        self.assertEqual(
            {player["name"] for player in teams[0]["players"]},
            {"Player A", "Player B", "Player C", "Player D", "Player E", "Player F", "Player G"},
        )

    def test_unexpected_scorecard_shape_fails_closed(self):
        with self.assertRaises(RuntimeError):
            scorecard_teams({"scoreCard": "unexpected"})


    def test_official_cricket_australia_fallback_uses_fixture_bound_dismissals(self):
        match = {"sources": [
            "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40727"
        ]}
        research = {
            "target_match": {"team_1": "Team A", "team_2": "Team B"},
            "teams": [
                {"name": "Team A", "players": [{"name": "Alpha"}, {"name": "Beta"}]},
                {"name": "Team B", "players": [{"name": "Gamma"}]},
            ],
        }
        card = {
            "fixture": {
                "id": 40727, "homeTeamId": 1, "awayTeamId": 2,
                "homeTeam": {"name": "Team A"}, "awayTeam": {"name": "Team B"},
                "innings": [
                    {"battingTeamId": 1, "batsmen": [
                        {"playerId": 10, "dismissalText": "c Keeper b Bowler"},
                        {"playerId": 11, "dismissalText": ""},
                    ]},
                    {"battingTeamId": 2, "batsmen": [
                        {"playerId": 12, "dismissalText": "not out"},
                    ]},
                ],
            },
            "players": [
                {"id": 10, "displayName": "Alpha"},
                {"id": 11, "displayName": "Beta"},
                {"id": 12, "displayName": "Gamma"},
            ],
        }
        with patch("scripts.poll_cricbuzz_dismissals.fetch_json", return_value=card):
            teams, source = cricket_australia_scorecard_teams(match, research, "123456")
        self.assertIn("Cricket Australia official scorecard", source)
        self.assertEqual(teams[0]["players"], [
            {"name": "Alpha", "status": "out"},
            {"name": "Beta", "status": "not_out"},
        ])
        self.assertEqual(teams[1]["players"], [
            {"name": "Gamma", "status": "not_out"},
        ])

    def test_official_fallback_rejects_wrong_fixture_teams(self):
        match = {"sources": [
            "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40727"
        ]}
        research = {
            "target_match": {"team_1": "Team A", "team_2": "Team B"},
            "teams": [
                {"name": "Team A", "players": [{"name": "Alpha"}]},
                {"name": "Team B", "players": [{"name": "Gamma"}]},
            ],
        }
        card = {
            "fixture": {
                "id": 40727, "homeTeamId": 1, "awayTeamId": 2,
                "homeTeam": {"name": "Wrong A"}, "awayTeam": {"name": "Wrong B"},
                "innings": [{"battingTeamId": 1, "batsmen": [{"playerId": 10, "dismissalText": "caught"}]}],
            },
            "players": [{"id": 10, "displayName": "Alpha"}],
        }
        with patch("scripts.poll_cricbuzz_dismissals.fetch_json", return_value=card):
            with self.assertRaises(RuntimeError):
                cricket_australia_scorecard_teams(match, research, "123456")


if __name__ == "__main__":
    unittest.main()
