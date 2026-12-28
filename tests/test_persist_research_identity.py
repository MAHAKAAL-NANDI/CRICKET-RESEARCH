import json
import tempfile
import unittest
from pathlib import Path

from scripts.persist_research_data import fixture_key, require_fixture_identity


class PersistResearchIdentityTests(unittest.TestCase):
    def write_fixture(self, folder, team_1="Team A", team_2="Team B", date="2026-12-20"):
        path = folder / "fixture.json"
        path.write_text(json.dumps({
            "target_match": {"team_1": team_1, "team_2": team_2, "date": date}
        }), encoding="utf-8")
        return path

    def test_fixture_key_uses_exact_teams_and_date(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path = self.write_fixture(folder)
            self.assertEqual(fixture_key(path), "Team A|Team B|2026-12-20")

    def test_matching_fixture_identity_is_allowed(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.write_fixture(folder)
            require_fixture_identity(folder, "Team A|Team B|2026-12-20")

    def test_replaced_fixture_identity_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.write_fixture(folder, team_1="Team C")
            with self.assertRaisesRegex(RuntimeError, "identity changed"):
                require_fixture_identity(folder, "Team A|Team B|2026-12-20")

    def test_missing_fixture_identity_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(RuntimeError, "identity changed"):
                require_fixture_identity(Path(temp), "Team A|Team B|2026-12-20")

    def test_incomplete_fixture_has_no_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            path = self.write_fixture(folder, date="")
            self.assertIsNone(fixture_key(path))


if __name__ == "__main__":
    unittest.main()
