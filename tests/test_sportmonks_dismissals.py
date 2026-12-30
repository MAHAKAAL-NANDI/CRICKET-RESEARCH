import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.poll_sportmonks_dismissals as sportmonks
from scripts.poll_sportmonks_dismissals import fixture_matches, resolve_fixture, build_snapshot, heartbeat_due


class SportmonksDismissalAdapterTests(unittest.TestCase):
    def setUp(self):
        self.target = {
            "date": "2026-12-24",
            "time": "19:00 IST",
            "venue": "Barabati Stadium, Cuttack, India",
            "team_1": "India",
            "team_2": "Sri Lanka",
        }
        self.research = {
            "target_match": self.target,
            "teams": [
                {"name": "India", "players": [{"name": f"India Player {i}"} for i in range(1, 12)]},
                {"name": "Sri Lanka", "players": [{"name": f"Sri Lanka Player {i}"} for i in range(1, 12)]},
            ],
        }
        self.fixture = {
            "id": 88771,
            "starting_at": "2026-12-24T13:30:00Z",
            "live": True,
            "localteam_id": 10,
            "visitorteam_id": 20,
            "localteam": {"id": 10, "name": "India"},
            "visitorteam": {"id": 20, "name": "Sri Lanka"},
            "venue": {"name": "Barabati Stadium"},
            "lineup": [
                {"id": i, "fullname": f"India Player {i}", "team_id": 10}
                for i in range(1, 12)
            ] + [
                {"id": i + 100, "fullname": f"Sri Lanka Player {i}", "team_id": 20}
                for i in range(1, 12)
            ],
            "balls": [
                {"batsman_id": 2, "score": {"is_wicket": True}},
                {"batsman_id": 3, "score": {"is_wicket": False}},
            ],
        }

    def test_persisted_live_state_remains_parseable_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "research.json"
            data = {"target_match": self.target, "live_state": {"dismissed_players": []}}
            with patch.object(sportmonks, "RESEARCH", path):
                sportmonks.persist_research_snapshot(data)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), data)

    def test_provider_heartbeat_is_due_when_missing_or_stale(self):
        from datetime import datetime, timedelta, timezone
        now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(heartbeat_due(None, now))
        self.assertFalse(heartbeat_due((now - timedelta(minutes=5)).isoformat(), now))
        self.assertTrue(heartbeat_due((now - timedelta(minutes=16)).isoformat(), now))
        self.assertTrue(heartbeat_due("not-a-timestamp", now))
        self.assertTrue(heartbeat_due(now.replace(tzinfo=None).isoformat(), now))

    def test_exact_fixture_matches_by_teams_local_date_and_ground(self):
        self.assertTrue(fixture_matches(self.fixture, self.target))
        self.assertEqual(resolve_fixture([self.fixture], self.target), "88771")

    def test_rejects_wrong_date(self):
        fixture = dict(self.fixture, starting_at="2026-12-25T13:30:00Z")
        self.assertFalse(fixture_matches(fixture, self.target))

    def test_rejects_wrong_ground(self):
        fixture = dict(self.fixture, venue={"name": "Eden Gardens"})
        self.assertFalse(fixture_matches(fixture, self.target))

    def test_rejects_non_live_fixture(self):
        fixture = dict(self.fixture, live=False)
        self.assertFalse(fixture_matches(fixture, self.target))

    def test_maps_only_explicit_wicket_to_registered_player(self):
        result = build_snapshot(self.fixture, self.research)
        out_names = [p["name"] for p in result["teams"][0]["players"] if p["status"] == "out"]
        self.assertEqual(out_names, ["India Player 2"])
        self.assertEqual(result["teams"][1]["players"][0]["status"], "not_out")

    def test_unverified_xi_skips_provider_without_failing_or_calling_api(self):
        with tempfile.TemporaryDirectory() as directory:
            research_path = Path(directory) / "research.json"
            output_path = Path(directory) / "github_output"
            research_path.write_text(json.dumps(self.research), encoding="utf-8")
            with patch.object(sportmonks, "RESEARCH", research_path), \
                 patch.object(sportmonks, "fetch_json", side_effect=AssertionError("API must not be called")), \
                 patch.dict(os.environ, {"SPORTMONKS_API_TOKEN": "test-token", "GITHUB_OUTPUT": str(output_path)}):
                self.assertEqual(sportmonks.main(), 0)
            self.assertEqual(output_path.read_text(encoding="utf-8"), "snapshot_changed=false\nnewly_out=[]\n")

    def test_rejects_unverified_or_incomplete_lineup(self):
        fixture = dict(self.fixture, lineup=self.fixture["lineup"][:-1])
        with self.assertRaisesRegex(RuntimeError, "lineup does not exactly"):
            build_snapshot(fixture, self.research)

    def test_rejects_wicket_for_unknown_batter_id(self):
        fixture = dict(self.fixture, balls=[{"batsman_id": 999, "score": {"is_wicket": True}}])
        with self.assertRaisesRegex(RuntimeError, "no batter mapped"):
            build_snapshot(fixture, self.research)


if __name__ == "__main__":
    unittest.main()
