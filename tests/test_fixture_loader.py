import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


squads = load("fetch_match_squads")
persist = load("persist_research_data")

FIXTURE = {
    "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2027-01-05",
                     "time": "19:30 IST", "venue": "Ground", "format": "T20"},
    "squad_source": "https://example.com/squads",
    "squads": {t: [f"{t} {i}" for i in range(12)] for t in ("Team A", "Team B")},
}


def run(data, fixture):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "research.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        path.with_name("fixture.json").write_text(json.dumps(fixture), encoding="utf-8")
        original, squads.DATA = squads.DATA, path
        try:
            squads.main()
            return json.loads(path.read_text(encoding="utf-8"))
        finally:
            squads.DATA = original


class FixtureLoaderTests(unittest.TestCase):
    def test_new_fixture_replaces_old_fixture_sections(self):
        result = run({"h2h_last_5": [1], "venue_last_10_matches": [1]}, FIXTURE)
        self.assertEqual(result["target_match"]["team_1"], "Team A")
        self.assertEqual([len(t["players"]) for t in result["teams"]], [12, 12])
        self.assertNotIn("h2h_last_5", result)
        self.assertNotIn("venue_last_10_matches", result)

    def test_completed_fixture_is_not_reactivated(self):
        data = {"last_completed_fixture_cleanup": {"fixture_key": "Team A|Team B|2027-01-05"}}
        self.assertEqual(run(data, FIXTURE), data)

    def test_short_squad_is_rejected(self):
        bad = {**FIXTURE, "squads": {"Team A": ["x"], "Team B": ["y"]}}
        with self.assertRaises(SystemExit):
            run({}, bad)


class MergeDeletionTests(unittest.TestCase):
    def test_local_deletion_is_not_restored(self):
        base = {"a": 1, "b": 2}
        self.assertEqual(persist.merge(base, {"a": 1}, {"a": 1, "b": 2, "c": 3}), {"a": 1, "c": 3})

    def test_remote_deletion_is_not_restored(self):
        base = {"a": 1, "b": 2}
        self.assertEqual(persist.merge(base, {"a": 9, "b": 2}, {"a": 1}), {"a": 9})


if __name__ == "__main__":
    unittest.main()
