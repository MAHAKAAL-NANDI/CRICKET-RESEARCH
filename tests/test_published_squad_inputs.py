import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import validate_published_squad_inputs as validator


class PublishedSquadInputTests(unittest.TestCase):
    def test_current_fixture_has_two_independently_sourced_14_player_squads(self):
        self.assertEqual(validator.main(), 0)

    def test_incomplete_roster_is_rejected(self):
        fixture = json.loads(validator.FIXTURE.read_text(encoding="utf-8"))
        fixture["squads"][fixture["target_match"]["team_1"]] = fixture["squads"][fixture["target_match"]["team_1"]][:-1]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.json"
            path.write_text(json.dumps(fixture), encoding="utf-8")
            with patch.object(validator, "FIXTURE", path):
                with self.assertRaises(SystemExit):
                    validator.main()


if __name__ == "__main__":
    unittest.main()
