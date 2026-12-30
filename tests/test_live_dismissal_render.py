"""Dismissed players remain in historical player records."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from test_renderer_paths import ROOT, fixture


class LiveDismissalRenderTests(unittest.TestCase):
    def test_dismissed_player_remains_in_history_records(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copytree(ROOT / "scripts", tmp / "scripts")
        (tmp / "data").mkdir()
        data = fixture()
        data["target_match"].update({"date": "2020-01-01", "time": "19:00", "cricbuzz_match_id": "12345"})
        data["squad_source"]["fixture_key"] = "A|B|2020-01-01"
        data["live_state"] = {"match_id": "12345", "dismissed_players": ["A Player 3"]}
        (tmp / "data" / "research.json").write_text(json.dumps(data), encoding="utf-8")
        path = tmp / "scripts" / "render_template_image.py"
        namespace = {"__file__": str(path), "__name__": "renderer_under_test"}
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), namespace)
        names = [p["name"] for team in namespace["TEAMS"] for p in team["players"]]
        self.assertIn("A Player 3", names)
        self.assertEqual(len(names), 22)


if __name__ == "__main__":
    unittest.main()
