import json
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "validate_squad_preview", Path(__file__).resolve().parents[1] / "scripts" / "validate_squad_preview.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class SquadPreviewValidationTests(unittest.TestCase):
    def sample(self):
        names = ["Team A", "Team B"]
        key = "Team A|Team B|2099-12-20"
        return {
            "target_match": {
                "team_1": names[0], "team_2": names[1], "date": "2099-12-20", "time": "20:00 IST",
                "ilt20_roster_urls": ["https://www.ilt20.ae/team/team-a/", "https://www.ilt20.ae/team/team-b/"]
            },
            "squad_source": {
                "source": "https://www.ilt20.ae/",
                "status": "published_squad", "fixture_key": key,
                "note": "Official season roster pages only; not a match-specific squad announcement or playing XI."
            },
            "teams": [{"name": n, "players": [{"name": f"Player {i}", "batting": ({"runs": 12} if i == 0 else {}), "bowling": ({"wickets": 1} if i == 0 else {})} for i in range(23)]} for n in names]
        }

    def validate(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "research.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(MODULE, "DATA", path):
                MODULE.main()

    def test_accepts_official_roster_preview_not_xi(self):
        self.validate(self.sample())

    def test_rejects_preview_when_player_statistics_are_empty(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["batting"] = {}
                player["bowling"] = {}
                player["recent_matches"] = []
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_fixture_key_mismatch(self):
        data = self.sample()
        data["squad_source"]["fixture_key"] = "Wrong|Fixture|2099-12-20"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_non_https_roster_sources(self):
        data = self.sample()
        data["target_match"]["ilt20_roster_urls"][0] = "http://www.ilt20.ae/team/team-a/"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_duplicate_names(self):
        data = self.sample()
        data["teams"][0]["players"][1]["name"] = data["teams"][0]["players"][0]["name"]
        with self.assertRaises(SystemExit):
            self.validate(data)

if __name__ == "__main__":
    unittest.main()
