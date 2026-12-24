import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_cricbuzz_player_histories import parse_rows, record_key, ProfileLinkParser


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

    def test_profile_link_parser_removes_role_suffixes(self):
        html = """
        <a href="https://www.cricbuzz.com/profiles/10940/kamindu-mendis">Kamindu Mendis <span>Batting Allrounder</span></a>
        <a href="https://www.cricbuzz.com/profiles/18515/tharindu-ratnayake">Tharindu Ratnayake Bowling Allrounder</a>
        """
        parser = ProfileLinkParser()
        parser.feed(html)
        self.assertEqual(parser.links[0][0], "Kamindu Mendis")
        self.assertEqual(parser.links[1][0], "Tharindu Ratnayake")

    def test_record_key_is_stable(self):
        a = {"date": "2026-11-01", "opponent": "NZ", "format": "T20I", "venue": "Hamilton"}
        b = {"date": "2026-11-01", "opponent": "nz", "format": "T20I", "venue": "Hamilton"}
        self.assertEqual(record_key(a), record_key(b))


if __name__ == "__main__":
    unittest.main()
