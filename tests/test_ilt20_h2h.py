import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import fetch_ilt20_h2h

class ILT20HeadToHeadTests(unittest.TestCase):
    def test_stores_five_exact_sourced_meetings_in_latest_first_order(self):
        fixture=json.loads(Path("fixtures/manual_target.json").read_text(encoding="utf-8"))
        payload={"target_match":{
            "fixture_id":fixture["fixture_id"],"team_1":fixture["team_1"],
            "team_2":fixture["team_2"],"date":fixture["date"],
            "ilt20_h2h_records":fixture["ilt20_h2h_records"]
        }}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"research.json"
            path.write_text(json.dumps(payload),encoding="utf-8")
            with patch.object(fetch_ilt20_h2h,"DATA",path):
                self.assertEqual(fetch_ilt20_h2h.main(),0)
            saved=json.loads(path.read_text(encoding="utf-8"))
        rows=saved["h2h_last_5"]
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[0]["date"],"2026-12-16")
        self.assertEqual(len({row["match_id"] for row in rows}),5)
        self.assertEqual(saved["h2h_last_5_source"],"Official ILT20 match centres and Cricbuzz scorecards")

    def test_rejects_duplicate_match_ids(self):
        fixture=json.loads(Path("fixtures/manual_target.json").read_text(encoding="utf-8"))
        rows=fixture["ilt20_h2h_records"]
        rows[-1]["match_id"]=rows[0]["match_id"]
        payload={"target_match":{
            "fixture_id":fixture["fixture_id"],"team_1":fixture["team_1"],
            "team_2":fixture["team_2"],"date":fixture["date"],
            "ilt20_h2h_records":rows
        }}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"research.json"
            path.write_text(json.dumps(payload),encoding="utf-8")
            with patch.object(fetch_ilt20_h2h,"DATA",path):
                with self.assertRaises(SystemExit):
                    fetch_ilt20_h2h.main()

if __name__=="__main__":
    unittest.main()
