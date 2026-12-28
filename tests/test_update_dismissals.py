import unittest
import io
import urllib.error
from unittest.mock import patch
from scripts.update_dismissals import apply_dismissals
from scripts.poll_cricbuzz_dismissals import validate_registered_official_xi, fetch_json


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

    def test_cricbuzz_dismissal_gate_requires_verified_xi_and_exact_registered_players(self):
        names_a = [f"Alpha Player {i}" for i in range(1, 12)]
        names_b = [f"Beta Player {i}" for i in range(1, 12)]
        research = {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-24"},
            "official_playing_xi": {
                "status": "confirmed",
                "target_match_key": "Team A|Team B|2026-12-24",
                "source": "https://www.google.com/search?q=official+playing+XI",
                "announced_at": "2026-12-24T12:00:00+00:00",\n                "verification_method": "Google Search evidence matched exact fixture and explicit playing XI announcement",
                "teams": {"Team A": names_a, "Team B": names_b},
            },
            "teams": [
                {"name": "Team A", "players": [{"name": name} for name in names_a]},
                {"name": "Team B", "players": [{"name": name} for name in names_b]},
            ],
        }
        self.assertEqual(validate_registered_official_xi(research), (True, "Registered player lists match the verified official XIs."))

        research["teams"][0]["players"].append({"name": "Reserve Player"})
        valid, reason = validate_registered_official_xi(research)
        self.assertFalse(valid)
        self.assertIn("exactly 11", reason)

    def test_cricbuzz_dismissal_gate_rejects_pending_xi(self):
        research = {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-24"},
            "official_playing_xi": {"status": "pending"},
            "teams": [
                {"name": "Team A", "players": [{"name": "Squad Member"}]},
                {"name": "Team B", "players": [{"name": "Squad Member 2"}]},
            ],
        }
        valid, reason = validate_registered_official_xi(research)
        self.assertFalse(valid)
        self.assertIn("not confirmed", reason)

    def test_cricbuzz_http_204_is_treated_as_no_live_payload(self):
        error = urllib.error.HTTPError("https://www.cricbuzz.com/api/mcenter/comm/12345", 204, "No Content", {}, io.BytesIO(b""))
        with patch("scripts.poll_cricbuzz_dismissals.urllib.request.urlopen", side_effect=error):
            self.assertEqual(fetch_json("https://www.cricbuzz.com/api/mcenter/comm/12345"), {})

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
