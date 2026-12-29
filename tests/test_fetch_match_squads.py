import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import fetch_match_squads as loader


class FetchMatchSquadsOrderingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.fixture_path = root / "fixture.json"
        self.research_path = root / "research.json"
        self.team_names = ["Perth Scorchers", "Sydney Thunder"]
        self.squads = {
            team: [f"{team} Player {i}" for i in range(12)]
            for team in self.team_names
        }
        self.xi = {
            team: names[:11]
            for team, names in self.squads.items()
        }
        self.fixture_path.write_text(json.dumps({
            "target_match": {
                "team_1": self.team_names[0],
                "team_2": self.team_names[1],
                "date": "2099-12-30",
            },
            "squad_source": "https://scores.example/squads",
            "squad_sources": {
                team: "https://scores.example/squads"
                for team in self.team_names
            },
            "squads": self.squads,
            "player_roles": {},
        }), encoding="utf-8")
        self.research_path.write_text(json.dumps({
            "target_match": {
                "team_1": self.team_names[0],
                "team_2": self.team_names[1],
                "date": "2099-12-30",
            },
            "official_playing_xi": {
                "status": "confirmed",
                "source": "https://board.example/scorecard",
                "announced_at": "2099-12-30T08:00:00Z",
                "teams": self.xi,
            },
            "teams": [],
        }), encoding="utf-8")
        self.xi_validator = types.SimpleNamespace(
            validate_official_xi=lambda data: (True, "verified exact-fixture XIs")
        )
        self.patches = patch.multiple(
            loader,
            DATA=self.research_path,
            FIXTURE=self.fixture_path,
        )
        self.patches.start()
        self.addCleanup(self.patches.stop)

    def run_loader(self, apply_verified_xi=False, preserve_published_squads=False, valid=True):
        validator = types.SimpleNamespace(
            validate_official_xi=lambda data: (valid, "verified" if valid else "pending")
        )
        with patch.dict(sys.modules, {"xi_validation": validator}):
            loader.main(apply_verified_xi=apply_verified_xi, preserve_published_squads=preserve_published_squads)

    def read_research(self):
        return json.loads(self.research_path.read_text(encoding="utf-8"))

    def test_verified_xi_does_not_trim_squads_before_history_collection(self):
        self.run_loader(preserve_published_squads=True)
        data = self.read_research()
        self.assertEqual([len(team["players"]) for team in data["teams"]], [12, 12])
        self.assertEqual(data["squad_source"]["status"], "published_match_squads")
        self.assertEqual(
            [player["name"] for player in data["teams"][0]["players"]],
            self.squads[self.team_names[0]],
        )

    def test_explicit_post_collection_filter_keeps_history_for_confirmed_xi(self):
        self.run_loader(preserve_published_squads=True)
        data = self.read_research()
        for team in data["teams"]:
            for player in team["players"]:
                player["history_status"] = "complete_last_10"
                player["history_verified_records"] = 10
                player["recent_matches"] = [{"match_id": player["name"] + "-match-1"}]
        self.research_path.write_text(json.dumps(data), encoding="utf-8")

        self.run_loader(apply_verified_xi=True)
        filtered = self.read_research()
        self.assertEqual([len(team["players"]) for team in filtered["teams"]], [11, 11])
        self.assertEqual(filtered["squad_source"]["status"], "official_playing_xi")
        for team in filtered["teams"]:
            self.assertTrue(all(player["history_status"] == "complete_last_10"
                                for player in team["players"]))
            self.assertTrue(all(player["recent_matches"] for player in team["players"]))
        self.assertNotIn(
            self.squads[self.team_names[0]][-1],
            [player["name"] for player in filtered["teams"][0]["players"]],
        )

    def test_legacy_default_still_trims_verified_xi_for_setup1_compatibility(self):
        self.run_loader()
        data = self.read_research()
        self.assertEqual([len(team["players"]) for team in data["teams"]], [11, 11])
        self.assertEqual(data["squad_source"]["status"], "official_playing_xi")

    def test_explicit_filter_refuses_unverified_xi(self):
        with self.assertRaises(SystemExit):
            self.run_loader(apply_verified_xi=True, valid=False)


    def test_role_is_verified_only_with_allowlisted_category_and_source_metadata(self):
        fixture = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        team = self.team_names[0]
        player_name = self.squads[team][0]
        fixture["player_roles"] = {
            team: {
                "Batter": [{
                    "name": player_name,
                    "role_category": "Batter",
                    "role_source_url": "https://team.example/player",
                    "role_source_name": "Official team profile",
                    "role_verified_at": "2026-12-28T12:00:00Z",
                }],
                "Bowler": [self.squads[team][1]],
            }
        }
        self.fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
        self.run_loader(preserve_published_squads=True)
        data = self.read_research()
        players = {player["name"]: player for player in data["teams"][0]["players"]}
        self.assertTrue(players[player_name]["role_verified"])
        self.assertEqual(players[player_name]["role_category"], "Batter")
        self.assertEqual(players[player_name]["role_source_name"], "Official team profile")
        self.assertFalse(players[self.squads[team][1]]["role_verified"])

if __name__ == "__main__":
    unittest.main()
