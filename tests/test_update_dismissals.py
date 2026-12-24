import unittest
from scripts.update_dismissals import apply_dismissals


class DismissalTests(unittest.TestCase):
    def setUp(self):
        self.research = {
            "teams": [
                {"name": "A", "players": [{"name": "Alpha"}, {"name": "Beta"}]},
                {"name": "B", "players": [{"name": "Gamma"}]},
            ],
            "live_state": {"dismissed_players": []},
        }


    def test_cricbuzz_snapshot_rejects_more_dismissals_than_innings_wickets(self):
        from scripts.poll_cricbuzz_dismissals import scorecard_teams
        payload = {"scoreCard": [{
            "batTeamDetails": {
                "batTeamName": "A",
                "batsmenData": {
                    "1": {"batName": "Alpha", "outDesc": "caught"},
                    "2": {"batName": "Beta", "outDesc": "bowled"},
                },
            },
            "scoreDetails": {"wickets": 1},
        }, {
            "batTeamDetails": {
                "batTeamName": "B",
                "batsmenData": {"1": {"batName": "Gamma", "outDesc": ""}},
            },
            "scoreDetails": {"wickets": 0},
        }]}
        with self.assertRaises(RuntimeError):
            scorecard_teams(payload)

    def test_confirmed_dismissal_is_recorded(self):
        scorecard = {
            "match_status": "live", "source": "test-feed",
            "teams": [{"name": "A", "players": [
                {"name": " Alpha  ", "status": "out"},
                {"name": "Beta", "status": "batting"},
            ]}],
        }
        self.assertEqual(apply_dismissals(self.research, scorecard), ["Alpha"])
        self.assertEqual(self.research["live_state"]["dismissed_players"], ["Alpha"])

    def test_cricbuzz_expanded_name_alias_matches_registered_short_name(self):
        self.research["teams"][0]["players"] = [{"name": "Mitch Marsh"}]
        scorecard = {"match_status": "live", "source": "test-feed", "teams": [
            {"name": "A", "players": [{"name": "Mitchell Marsh", "status": "out"}]}
        ]}
        self.assertEqual(apply_dismissals(self.research, scorecard), ["Mitch Marsh"])

    def test_cricbuzz_macalister_wright_matches_registered_mac_wright(self):
        self.research["teams"][0]["players"] = [{"name": "Mac Wright"}]
        scorecard = {"match_status": "live", "source": "test-feed", "teams": [
            {"name": "A", "players": [{"name": "Macalister Wright", "status": "out"}]}
        ]}
        self.assertEqual(apply_dismissals(self.research, scorecard), ["Mac Wright"])
        self.assertEqual(self.research["live_state"]["dismissed_players"], ["Mac Wright"])

    def test_cricbuzz_thomas_stewart_rogers_matches_registered_tom_rogers(self):
        self.research["teams"][0]["players"] = [{"name": "Tom Rogers"}]
        scorecard = {"match_status": "live", "source": "test-feed", "teams": [
            {"name": "A", "players": [{"name": "Thomas Stewart Rogers", "status": "out"}]}
        ]}
        self.assertEqual(apply_dismissals(self.research, scorecard), ["Tom Rogers"])
        self.assertEqual(self.research["live_state"]["dismissed_players"], ["Tom Rogers"])

    def test_not_out_is_not_removed(self):
        scorecard = {"match_status": "live", "teams": [
            {"players": [{"name": "Alpha", "status": "batting"}]}
        ]}
        self.assertEqual(apply_dismissals(self.research, scorecard), [])
        self.assertEqual(self.research["live_state"]["dismissed_players"], [])

    def test_refuses_non_live_scorecard(self):
        with self.assertRaises(ValueError):
            apply_dismissals(self.research, {"match_status": "upcoming", "teams": []})

    def test_refuses_unknown_name_without_fuzzy_match(self):
        scorecard = {"match_status": "live", "teams": [
            {"players": [{"name": "Alphaa", "status": "out"}]}
        ]}
        with self.assertRaises(ValueError):
            apply_dismissals(self.research, scorecard)

    def test_corrected_snapshot_removes_stale_dismissals(self):
        self.research["live_state"]["dismissed_players"] = ["Beta"]
        scorecard = {"match_status": "live", "teams": [
            {"name": "A", "players": [
                {"name": "Alpha", "status": "out"},
                {"name": "Beta", "status": "batting"}
            ]},
            {"name": "B", "players": [{"name": "Gamma", "status": "not_out"}]}
        ]}
        apply_dismissals(self.research, scorecard)
        self.assertEqual(self.research["live_state"]["dismissed_players"], ["Alpha"])

    def test_live_provider_snapshot_never_restores_prior_dismissal(self):
        self.research["live_state"]["dismissed_players"] = ["Beta"]
        scorecard = {"match_status": "live", "teams": [
            {"name": "A", "players": [
                {"name": "Alpha", "status": "out"},
                {"name": "Beta", "status": "not_out"}
            ]},
            {"name": "B", "players": [{"name": "Gamma", "status": "not_out"}]}
        ]}
        self.assertEqual(apply_dismissals(self.research, scorecard, preserve_existing=True), ["Alpha"])
        self.assertEqual(self.research["live_state"]["dismissed_players"], ["Alpha", "Beta"])

    def test_empty_scorecard_does_not_clear_existing_dismissals(self):
        self.research["live_state"]["dismissed_players"] = ["Beta"]
        with self.assertRaises(ValueError):
            apply_dismissals(self.research, {"match_status": "live", "teams": []})
        self.assertEqual(self.research["live_state"]["dismissed_players"], ["Beta"])


if __name__ == "__main__":
    unittest.main()
