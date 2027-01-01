import re
import unittest

from scripts.fetch_espn_player_histories import (
    FORMAT_ALIASES,
    PROFILE_IDS,
    to_record,
    rows_from_html,
)

class ESPNPlayerHistoryTests(unittest.TestCase):
    def test_current_bbl_squad_players_have_candidate_profile_ids(self):
        expected = {
            "hugoburdon": "1292752",
            "matthewgilkes": "1081730",
            "albertesterhuysen": "1499151",
            "willmalajczuk": "1503855",
            "calvinharrison": "859899",
            "joelcurtis": "1334874",
            "reileymark": "1446917",
            "aidanoconnor": "1415033",
            "harrydixon": "1357423",
            "samelliott": "1219974",
            "matthennig": "1446921",
            "callumstow": "1446918",
            "tomstraker": "1356606",
            "matthewspoors": "1062334",
            "mitchperry": "1088619",
            "austinanlezark": "1357425",
            "liamblackford": "1295849",
        }
        for name, player_id in expected.items():
            self.assertEqual(PROFILE_IDS[name][0], player_id)

    def test_modern_cricinfo_matches_table_is_parsed_for_t20_scorecards(self):
        html = """
        <table><thead><tr><th>Match</th><th>Bat</th><th>Wkt</th><th>Date</th><th>Ground</th><th>Format</th></tr></thead>
        <tbody><tr><td><a href="https://www.cricinfo.com/series/big-bash-league-2026-27-1545470/melbourne-renegades-vs-perth-scorchers-1st-match-1545498/full-scorecard">Scorchers vs Renegades</a></td><td>31*</td><td>--</td><td>11-Dec-2026</td><td>Chennai</td><td><a title="T20">T20</a></td></tr></tbody></table>
        """
        rows = rows_from_html(html)
        self.assertEqual(len(rows), 1)
        record = to_record(rows[0], "2026-12-30", "Will Malajczuk", "1503855")
        self.assertIsNotNone(record)
        self.assertEqual(record["match_id"], "espn_scorecard:1545498")
        self.assertEqual(record["format"], "T20")
        self.assertNotIn("fetched_at", record)
        from scripts.history_provenance import is_complete_history_provenance
        self.assertFalse(is_complete_history_provenance(record))
        self.assertEqual(record["batting"]["runs"], 31)
        self.assertEqual(record["bowling"], {"status": "did_not_bowl"})

    def test_profile_collector_does_not_rotate_hosts_after_403(self):
        import json
        import tempfile
        import urllib.error
        from pathlib import Path
        from unittest.mock import patch
        from scripts import fetch_espn_player_histories as collector

        payload = {
            "target_match": {"format": "T20", "gender": "male", "date": "2026-12-31"},
            "teams": [{"players": [{"name": "Hugo Burdon", "recent_matches": []}]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "research.json"
            data_path.write_text(json.dumps(payload), encoding="utf-8")
            blocked = urllib.error.HTTPError("https://www.espncricinfo.com", 403, "Forbidden", {}, None)
            with patch.object(collector, "DATA", data_path), patch.object(collector, "fetch", side_effect=blocked) as fetcher:
                self.assertEqual(collector.main(), 1)
            self.assertEqual(fetcher.call_count, 1)
            self.assertIn("BLOCKED_PROVIDER", json.loads(data_path.read_text())["espncricinfo_profile_failures"]["Hugo Burdon"])

    def test_profile_collector_does_not_count_legacy_rows_as_verified(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from scripts import fetch_espn_player_histories as collector

        legacy = [{
            "date": f"2026-12-{day:02d}", "opponent": f"Opponent {day}",
            "match_id": f"espn_scorecard:{day}",
            "source": f"https://www.espncricinfo.com/series/example/full-scorecard/{day}",
            "source_url": f"https://www.espncricinfo.com/series/example/full-scorecard/{day}",
            "source_name": "ESPNcricinfo scorecard",
            "fetched_at": "2026-12-20T12:00:00Z",
            "batting": {"runs": 10}, "bowling": {"wickets": 1},
        } for day in range(1, 11)]
        payload = {
            "target_match": {"format": "T20", "gender": "male", "date": "2026-12-31"},
            "teams": [{"players": [{"name": "Hugo Burdon", "recent_matches": legacy}]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "research.json"
            data_path.write_text(json.dumps(payload), encoding="utf-8")
            html = '<table><tr><th>Match</th><th>Bat</th><th>Wkt</th><th>Date</th><th>Ground</th><th>Format</th></tr></table>'
            with patch.object(collector, "DATA", data_path), patch.object(collector, "fetch", return_value=html):
                self.assertEqual(collector.main(), 1)
            saved = json.loads(data_path.read_text())
            self.assertEqual(saved["teams"][0]["players"][0].get("espn_profile_summary_diagnostics", []), [])
            self.assertEqual(len(saved["teams"][0]["players"][0]["recent_matches"]), 10)

    def test_other_t20_is_normalized_to_mens_t20(self):
        self.assertEqual(FORMAT_ALIASES["OTHERT20"], "T20")
        self.assertEqual(FORMAT_ALIASES["OTHER T20"], "T20")

    def test_other_t20_scorecard_becomes_a_verified_t20_history_record(self):
        row = {
            "match": "NT Strike vs ACT",
            "scorecard_url": (
                "https://www.cricinfo.com/series/top-end-t20-series-australia-2026-"
                "1548889/northern-territory-strike-vs-australian-capital-territory-"
                "13th-match-1549035/full-scorecard"
            ),
            "bat": "17*",
            "bowl": "2/16",
            "date": "24-Aug-2026",
            "ground": "Darwin",
            "format": "OTHERT20",
        }
        record = to_record(row, "2026-12-27", "Reiley Mark", "1446917")
        self.assertIsNotNone(record)
        self.assertEqual(record["format"], "T20")
        self.assertEqual(record["match_id"], "espn_scorecard:1549035")
        self.assertEqual(record["batting"]["runs"], 17)
        self.assertEqual(record["bowling"]["wickets"], 2)
        self.assertEqual(record["gender"], "male")

    def test_profile_match_is_kept_when_player_did_not_bat_or_bowl(self):
        row = {
            "match": "Thunder vs Sixers",
            "scorecard_url": (
                "https://www.cricinfo.com/series/big-bash-league-2026-27-"
                "1545470/sydney-thunder-vs-sydney-sixers-6th-match-1545503/full-scorecard"
            ),
            "bat": "--",
            "bowl": "--",
            "date": "18-Dec-2026",
            "ground": "Sydney",
            "format": "T20",
        }
        record = to_record(row, "2026-12-27", "Hugo Burdon", "1292752")
        self.assertIsNotNone(record)
        self.assertEqual(record["batting"], {"status": "did_not_bat"})
        self.assertEqual(record["bowling"], {"status": "did_not_bowl"})

    def test_synthetic_six_column_player_matches_table_is_parsed(self):
        from pathlib import Path

        fixture = Path(__file__).parent / "fixtures" / "espn_player_matches_jake_scott_six_column_synthetic.html"
        rows = rows_from_html(fixture.read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["format"], "T20")
        self.assertEqual(rows[0]["date"], "02-Dec-2026")
        self.assertEqual(rows[0]["bowl"], "--")
        # example.invalid links deliberately cannot be promoted to evidence.
        record = to_record(rows[0], "2026-12-31", "Jake Scott", "1512023")
        self.assertIsNone(record)

    def test_synthetic_five_column_player_matches_table_is_parsed(self):
        from pathlib import Path

        fixture = Path(__file__).parent / "fixtures" / "espn_player_matches_harry_dixon_five_column_synthetic.html"
        rows = rows_from_html(fixture.read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["format"], "T20")
        self.assertEqual(rows[0]["date"], "01-Dec-2026")
        self.assertEqual(rows[0]["bowl"], "")
        # example.invalid links deliberately cannot be promoted to evidence.
        record = to_record(rows[0], "2026-12-31", "Harry Dixon", "1357423")
        self.assertIsNone(record)

    def test_synthetic_austin_anlezark_profile_heading_and_match_table_parse(self):
        from pathlib import Path
        from scripts.espn_profile_registry import identity_name_matches

        fixture = Path(__file__).parent / "fixtures" / "espn_player_matches_austin_anlezark_synthetic.html"
        html = fixture.read_text(encoding="utf-8")
        self.assertIn("<h1", html)
        self.assertTrue(identity_name_matches("Austin Anlezark HOME", "Austin Anlezark"))
        rows = rows_from_html(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["match"], "Example Team vs Example Opponent")
        self.assertEqual(rows[0]["date"], "24-Nov-2026")
        self.assertEqual(rows[0]["ground"], "Example Ground")
        self.assertEqual(rows[0]["format"], "T20")
        match_id = re.search(r"-(\d+)/full-scorecard$", rows[0]["scorecard_url"])
        self.assertIsNotNone(match_id)
        self.assertEqual(match_id.group(1), "1544878")

    def test_womens_t20i_record_uses_verified_target_gender(self):
        row = {
            "match": "South Africa Women vs India Women",
            "scorecard_url": "https://www.espncricinfo.com/series/example/scorecard/12345/full-scorecard",
            "bat": "12", "bowl": "0/10", "date": "10-Dec-2026",
            "ground": "Potchefstroom", "format": "T20I",
        }
        record = to_record(row, "2026-12-28", "Sample Player", "99", "female")
        self.assertEqual(record["gender"], "female")

if __name__ == "__main__":
    unittest.main()
