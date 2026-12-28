import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_cricbuzz_player_histories import parse_rows, record_key, ProfileLinkParser, merge_t20_records
from fetch_espn_player_histories import rows_from_html, to_record


class CricbuzzPlayerHistoryTests(unittest.TestCase):
    def test_batting_parser_keeps_pre_fixture_cross_format_records(self):
        html = """
        <table><thead><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr></thead>
        <tbody>
        <tr><td colspan="8">India tour of New Zealand 2026</td></tr>
        <tr><td>45(19)</td><td>NZ</td><td>T20I</td><td>Wellington</td><td>27 Oct 26</td><td>236.8</td><td>4</td><td>4</td></tr>
        <tr><td>20(22)</td><td>IND</td><td>ODI</td><td>Ahmedabad</td><td>19 Dec 26</td><td>90.9</td><td>0</td><td>1</td></tr>
        <tr><td>4(8)</td><td>NZ</td><td>T20I</td><td>Christchurch</td><td>24 Oct 26</td><td>50</td><td>0</td><td>0</td></tr>
        <tr><td>12(18)</td><td>QLD</td><td>First Class</td><td>Sydney</td><td>03 Dec 26</td><td>66.7</td><td>1</td><td>0</td></tr>
        <tr><td>7(9)</td><td>SA</td><td>List A</td><td>Adelaide</td><td>16 Nov 26</td><td>77.8</td><td>1</td><td>0</td></tr>
        </tbody></table>
        """
        rows = parse_rows(html, "batting", "2026-12-22")
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["batting"]["runs"], 45)
        self.assertEqual({r["format"] for r in rows}, {"T20I", "TEST", "ODI"})
        self.assertEqual(rows[0]["batting"]["balls"], 19)
        self.assertEqual(rows[0]["competition"], "India tour of New Zealand 2026")

    def test_dnb_and_bowling_figures_are_preserved(self):
        batting = """
        <table><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr>
        <tr><td>DNB</td><td>NZ</td><td>T20I</td><td>Hamilton</td><td>01 Nov 26</td><td>DNB</td><td>DNB</td><td>DNB</td></tr></table>
        """
        bowling = """
        <table><tr><th>Wickets</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>Economy</th><th>Overs</th><th>Maidens</th></tr>
        <tr><td>1-45</td><td>NZ</td><td>T20I</td><td>Hamilton</td><td>01 Nov 26</td><td>11.2</td><td>4</td><td>0</td></tr></table>
        """
        b = parse_rows(batting, "batting", "2026-12-22")[0]
        w = parse_rows(bowling, "bowling", "2026-12-22")[0]
        self.assertEqual(b["batting"]["status"], "did_not_bat")
        self.assertEqual(w["bowling"]["wickets"], 1)
        self.assertEqual(w["bowling"]["runs"], 45)
        self.assertEqual(w["bowling"]["overs"], "4")

    def test_verified_current_bbl_squad_profile_registry_covers_history_gaps(self):
        from fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS
        expected = {
            "timward", "finnallen", "austinanlezark", "liamblackford",
            "jamieoverton", "marcusbean", "blakemacdonald", "hamishmckenzie",
        }
        self.assertTrue(expected.issubset(KNOWN_PROFILE_LINKS))
        self.assertEqual(KNOWN_PROFILE_LINKS["liamblackford"][0], "1462870")
        self.assertEqual(KNOWN_PROFILE_LINKS["finnallen"][1], "finn-allen-c")
        self.assertEqual(KNOWN_PROFILE_LINKS["jamieoverton"][1], "j-overton")

    def test_cricbuzz_supplement_preserves_independently_audited_short_career(self):
        from fetch_cricbuzz_player_histories import history_status_for_records
        player = {
            "history_status": "complete_career_under_10",
            "history_career_coverage": {
                "career_t20_appearances": 3,
                "verified_match_records": 3,
                "coverage_complete": True,
                "evidence": [
                    {"source_url": "https://www.cricket.com.au/player", "source_name": "CA", "finding": "3 appearances"},
                    {"source_url": "https://cricketarchive.com/player", "source_name": "CricketArchive", "finding": "3 appearances"},
                ],
            },
        }
        ordered = [{"match_id": f"m{i}"} for i in range(3)]
        self.assertEqual(history_status_for_records(player, ordered), "complete_career_under_10")

    def test_cricbuzz_supplement_does_not_preserve_short_career_when_count_changes(self):
        from fetch_cricbuzz_player_histories import history_status_for_records
        player = {
            "history_status": "complete_career_under_10",
            "history_career_coverage": {
                "career_t20_appearances": 3, "verified_match_records": 3,
                "coverage_complete": True, "evidence": [{}, {}],
            },
        }
        ordered = [{"match_id": f"m{i}"} for i in range(4)]
        self.assertEqual(history_status_for_records(player, ordered), "partial_verified_history")

    def test_run490_published_squad_profiles_have_exact_cricbuzz_ids(self):
        from fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS
        expected = {
            "olipatterson": ("1431019", "oli-patterson"),
            "callumvidler": ("53776", "callum-vidler"),
            "lachlanbangs": ("23181", "lachlan-bangs"),
            "mitchellperry": ("15760", "mitchell-perry"),
        }
        for name, profile in expected.items():
            self.assertEqual(KNOWN_PROFILE_LINKS[name], profile)

    def test_profile_link_parser_removes_role_suffixes(self):
        html = """
        <a href="https://www.cricbuzz.com/profiles/10940/kamindu-mendis">Kamindu Mendis <span>Batting Allrounder</span></a>
        <a href="https://www.cricbuzz.com/profiles/18515/tharindu-ratnayake">Tharindu Ratnayake Bowling Allrounder</a>
        """
        parser = ProfileLinkParser()
        parser.feed(html)
        self.assertEqual(parser.links[0][0], "Kamindu Mendis")
        self.assertEqual(parser.links[1][0], "Tharindu Ratnayake")


    def test_espn_profile_table_parser_preserves_scorecard_link_and_columns(self):
        html = """
        <table>
          <thead><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr></thead>
          <tbody><tr>
            <td><a href="https://www.cricinfo.com/series/sheffield-shield-2026-27-1544841/new-south-wales-vs-tasmania-2nd-match-1544865/full-scorecard">NSW vs Tasmania</a></td>
            <td>8*</td><td>3/36 &amp; 0/75</td><td>07-Oct-2026</td>
            <td><a href="https://www.cricinfo.com/cricket-grounds/sydney-cricket-ground-56544">Sydney</a></td>
            <td><a href="https://www.cricinfo.com/series/sheffield-shield-2026-27-1544841/new-south-wales-vs-tasmania-2nd-match-1544865/full-scorecard">FC</a></td>
          </tr></tbody>
        </table>
        """
        rows = rows_from_html(html)
        self.assertEqual(len(rows), 1)
        self.assertIn("1544865", rows[0]["scorecard_url"])
        self.assertEqual(rows[0]["bowl"], "3/36 & 0/75")

    def test_espn_row_conversion_keeps_only_verified_pre_fixture_scorecards(self):
        row = {
            "match": "NSW vs Tasmania", "bat": "8*", "bowl": "3/36 & 0/75",
            "date": "07-Oct-2026", "ground": "Sydney", "format": "FC",
            "scorecard_url": "https://www.cricinfo.com/series/sheffield-shield-2026-27-1544841/new-south-wales-vs-tasmania-2nd-match-1544865/full-scorecard",
        }
        record = to_record(row, "2026-12-26", "Bryce Jackson", "1337529")
        self.assertEqual(record["format"], "TEST")
        self.assertEqual(record["match_id"], "espn_scorecard:1544865")
        self.assertEqual(record["batting"]["runs"], 8)
        self.assertEqual(record["bowling"]["wickets"], 3)
        self.assertEqual(record["bowling"]["runs"], 111)
        self.assertEqual(record["source"], row["scorecard_url"])
        row["date"] = "27-Dec-2026"
        self.assertIsNone(to_record(row, "2026-12-26", "Bryce Jackson", "1337529"))

    def test_history_merge_selects_ten_t20_family_rows_before_cross_format_cap(self):
        rows = []
        for i in range(1, 13):
            rows.append({"date": f"2026-{i:02d}-01", "opponent": f"OP{i}", "format": "T20",
                         "venue": "Ground", "source": "https://example.com/card",
                         "match_id": f"t20-{i}", "batting": {"runs": 1},
                         "bowling": {"wickets": 0}})
        rows.extend([
            {"date": "2026-12-20", "opponent": "ODI", "format": "ODI", "venue": "Ground",
             "source": "https://example.com/odi", "match_id": "odi-1",
             "batting": {"runs": 2}, "bowling": {"wickets": 0}},
            {"date": "2026-12-19", "opponent": "Test", "format": "TEST", "venue": "Ground",
             "source": "https://example.com/test", "match_id": "test-1",
             "batting": {"runs": 3}, "bowling": {"wickets": 0}},
        ])
        selected = merge_t20_records(rows, [])
        self.assertEqual(len(selected), 10)
        self.assertTrue(all(row["format"] in {"T20", "T20I", "IT20"} for row in selected))
        self.assertEqual(selected[0]["date"], "2026-12-01")

    def test_record_key_is_stable(self):
        a = {"date": "2026-11-01", "opponent": "NZ", "format": "T20I", "venue": "Hamilton"}
        b = {"date": "2026-11-01", "opponent": "nz", "format": "T20I", "venue": "Hamilton"}
        self.assertEqual(record_key(a), record_key(b))


if __name__ == "__main__":
    unittest.main()
