"""Research must still be saved when a ground has fewer than ten verified matches."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.persist_research_data import publish


class ShortVenueSampleTests(unittest.TestCase):
    def test_saves_research_without_ground_stats(self):
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as temp:
            os.chdir(temp)
            try:
                subprocess.run(["git", "init", "-q"], check=True)
                folder = Path("data")
                folder.mkdir()
                match = {"team_1": "A", "team_2": "B", "date": "2026-12-27"}
                (folder / "fixture.json").write_text(json.dumps({"target_match": match}))
                local = {
                    "target_match": match,
                    "venue_last_10_matches": [{"date": "2026-01-01", "teams": "A vs B",
                                               "score": "150/5 vs 140/9", "result": "A won by 10 runs"}],
                    "ground_stats": {"average_first_innings": 999},
                }
                publish(folder, folder / "research.json", {}, local, False, False, "A|B|2026-12-27")
                saved = json.loads((folder / "research.json").read_text())
            finally:
                os.chdir(previous)
        self.assertEqual(len(saved["venue_last_10_matches"]), 1)
        self.assertEqual(saved["ground_stats"], {})


if __name__ == "__main__":
    unittest.main()
