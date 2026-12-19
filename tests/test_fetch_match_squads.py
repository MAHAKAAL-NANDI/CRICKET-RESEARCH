import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fetch_match_squads.py"
SPEC = importlib.util.spec_from_file_location("fetch_match_squads", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FetchMatchSquadsContractTests(unittest.TestCase):
    def test_published_squad_status_matches_preview_validator_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "research.json"
            data_path.write_text(json.dumps({
                "target_match": {
                    "team_1": "South Africa Women",
                    "team_2": "India Women",
                    "date": "2026-12-19",
                    "format": "ODI",
                }
            }), encoding="utf-8")
            with patch.object(MODULE, "DATA", data_path):
                MODULE.main()
            saved = json.loads(data_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["squad_source"]["status"], "published_match_squads")
            self.assertEqual(saved["squad_source"]["fixture_key"],
                             "South Africa Women|India Women|2026-12-19")


if __name__ == "__main__":
    unittest.main()
