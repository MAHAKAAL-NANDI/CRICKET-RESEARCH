import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "fetch_google_discovered_venue.py"
SPEC = importlib.util.spec_from_file_location("google_venue", MODULE_PATH)
google_venue = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(google_venue)


class GoogleDiscoveredVenueTests(unittest.TestCase):
    def test_same_ground_history_is_separate_for_each_team(self):
        rows = [
            {"date":f"2025-01-{i:02d}", "teams":teams, "score":"150/5 vs 140/8"}
            for i, teams in enumerate(
                ["Team A vs X", "Team B vs Y", "Team A vs Z", "Team B vs Q",
                 "Team A vs R", "Team B vs S", "Team A vs T", "Team B vs U",
                 "Team A vs V", "Team B vs W"], 1
            )
        ]
        by_team = google_venue.build_same_ground_by_team(rows, ["Team A", "Team B"])
        self.assertEqual(len(by_team["Team A"]), 5)
        self.assertEqual(len(by_team["Team B"]), 5)
        self.assertEqual(by_team["Team A"][0]["opponent"], "V")
        self.assertEqual(by_team["Team B"][0]["opponent"], "W")

    def test_same_ground_history_normalizes_bbl_abbreviations(self):
        rows = [
            {"date": f"2025-02-{i:02d}", "teams": teams, "score": "150/5 vs 140/8"}
            for i, teams in enumerate(
                ["Sixers vs Stars", "Heat vs Thunder", "Sydney Sixers vs Renegades",
                 "Brisbane Heat vs Hurricanes", "Sixers vs Scorchers",
                 "Heat vs Strikers", "Sixers vs Thunder", "Heat vs Stars",
                 "Sixers vs Heat", "Heat vs Renegades"], 1
            )
        ]
        by_team = google_venue.build_same_ground_by_team(rows, ["Sydney Sixers", "Brisbane Heat"])
        self.assertEqual(len(by_team["Sydney Sixers"]), 5)
        self.assertEqual(len(by_team["Brisbane Heat"]), 5)
        self.assertEqual(by_team["Sydney Sixers"][0]["opponent"], "Heat")
        self.assertEqual(by_team["Brisbane Heat"][0]["opponent"], "Renegades")

    def test_venue_filter_excludes_odi_and_unlabelled_gender(self):
        row = {"date": "2025-01-01", "teams": "Sixers vs Heat", "score": "150/5 vs 140/8",
               "result": "Sixers won by 10 runs", "venue": "Sydney Cricket Ground",
               "format": "ODI", "gender": "male", "source": "https://scores.example/match"}
        self.assertFalse(google_venue.is_eligible_mens_t20_venue_row(row, "Sydney Cricket Ground", "2025-12-31"))
        row["format"] = "T20"
        row.pop("gender")
        self.assertFalse(google_venue.is_eligible_mens_t20_venue_row(row, "Sydney Cricket Ground", "2025-12-31"))

    def test_molyneux_park_uses_verified_nzc_archive_scorecard_fallback(self):
        rows = google_venue.known_archive_scorecards("Molyneux Park, Alexandra, New Zealand")
        self.assertEqual(len(rows), 4)
        self.assertEqual({row["match_id"] for row in rows}, {
            "nzc:tt8605", "espn:1233999", "espn:1409485", "espn:1452590"
        })
        for row in rows:
            self.assertTrue(google_venue.is_eligible_mens_t20_venue_row(
                row, "Molyneux Park, Alexandra, New Zealand", "2026-12-27"
            ))
            self.assertTrue(row["source_url"].startswith("https://"))
        self.assertEqual(rows[0]["date"], "2019-12-30")

    def test_barabati_stadium_resolves_to_known_exact_ground_records(self):
        self.assertEqual(
            google_venue.venue_slug("Barabati Stadium, Cuttack, India"),
            "ind-barabati-stadium-cuttack",
        )

    def test_google_url_rejects_non_primecaptain_and_extracts_redirect(self):
        self.assertEqual(google_venue.clean_google_url("https://example.com/x"), "")
        self.assertEqual(google_venue.clean_google_url("https://www.cricinfo.com/records/ground/team-match-results/foo"), "https://www.cricinfo.com/records/ground/team-match-results/foo")
        self.assertEqual(google_venue.clean_google_url("https://cricinfo.com.evil.example/x"), "")
        self.assertEqual(
            google_venue.clean_google_url("/url?q=https%3A%2F%2Fprimecaptain.com%2Fcricket%2Frecords%2Fvenues-grounds%2Ffoo%2F"),
            "https://primecaptain.com/cricket/records/venues-grounds/foo/",
        )

    def test_discovers_allowlisted_espncricinfo_ground_results(self):
        page = '<a href="https://www.cricinfo.com/records/ground/team-match-results/ind-niranjan-shah-stadium-rajkot-2401/twenty20-matches-6">Match results</a>'
        with patch.object(google_venue, "fetch", return_value=page):
            found = google_venue.discover_source_url("Rajkot T20 match results", "ind-niranjan-shah-stadium-rajkot", {"cricinfo.com", "www.cricinfo.com"})
        self.assertIn("/team-match-results/", found)
    def test_collect_rows_requires_both_innings_and_excludes_target_date(self):
        results = """
        <table><tr><th>Team 1</th><th>Team 2</th><th>Winner</th><th>Margin</th><th>Ground</th><th>Match Date</th></tr>
        <tr><td>India</td><td>Sri Lanka</td><td>India</td><td>91 runs</td><td>Rajkot</td><td>Jan 7, 2023</td></tr>
        <tr><td>India</td><td>England</td><td>England</td><td>26 runs</td><td>Rajkot</td><td>Jan 28, 2025</td></tr>
        </table>
        """
        totals = """
        <table><tr><th>Team</th><th>Score</th><th>Overs</th><th>Inns</th><th>Opposition</th><th>Match Date</th></tr>
        <tr><td>India</td><td>228/5</td><td>20.0</td><td>1</td><td>v Sri Lanka</td><td>Jan 7, 2023</td></tr>
        <tr><td>Sri Lanka</td><td>137</td><td>16.4</td><td>2</td><td>v India</td><td>Jan 7, 2023</td></tr>
        <tr><td>England</td><td>171/9</td><td>20.0</td><td>2</td><td>v India</td><td>Jan 28, 2025</td></tr>
        <tr><td>India</td><td>145/9</td><td>20.0</td><td>1</td><td>v England</td><td>Jan 28, 2025</td></tr>
        </table>
        """
        with patch.object(google_venue, "fetch", side_effect=[results, totals]):
            rows = google_venue.collect_rows("https://primecaptain.com/results", "https://primecaptain.com/totals", "Niranjan Shah Stadium, Rajkot, India", "2026-12-22")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["score"], "228/5 (20.0) vs 137 (16.4)")
        self.assertEqual(rows[0]["result"], "India won by 91 runs")
        self.assertEqual(rows[0]["format"], "T20I")
        self.assertEqual(rows[1]["date"], "2025-01-28")
        with patch.object(google_venue, "fetch", side_effect=[results, totals]):
            rows_before_2024 = google_venue.collect_rows("https://primecaptain.com/results", "https://primecaptain.com/totals", "Niranjan Shah Stadium, Rajkot, India", "2024-01-01")
        self.assertEqual(len(rows_before_2024), 1)
        self.assertEqual(rows_before_2024[0]["date"], "2023-01-07")

    def test_google_redirect_is_unwrapped_and_approved_host_is_kept(self):
        href = "/url?q=https%3A%2F%2Fwww.espncricinfo.com%2Fcricket%2Frecords%2Fground%2Ftest-ground-123"
        self.assertEqual(google_venue.clean_google_url(href, {"espncricinfo.com", "www.espncricinfo.com"}),
                         "https://www.espncricinfo.com/cricket/records/ground/test-ground-123")

    def test_google_result_rejects_unapproved_hosts(self):
        self.assertEqual(google_venue.clean_google_url("https://example.com/test-ground-123", {"espncricinfo.com"}), "")

    def test_discovery_requires_matching_slug_on_allowlisted_host(self):
        html = ('<a href="https://www.espncricinfo.com/cricket/records/ground/other-ground-9">Other</a>'
                '<a href="https://www.espncricinfo.com/cricket/records/ground/test-ground-123">Target</a>')
        with patch.object(google_venue, "fetch", return_value=html):
            self.assertEqual(google_venue.discover_source_url("venue query", "test-ground-123",
                {"espncricinfo.com", "www.espncricinfo.com"}),
                "https://www.espncricinfo.com/cricket/records/ground/test-ground-123")

    def test_discovery_falls_back_to_raw_href_when_anchor_markup_is_incomplete(self):
        html = '<a href="https://www.espncricinfo.com/cricket/records/ground/test-ground-123'
        with patch.object(google_venue, "fetch", return_value=html):
            self.assertEqual(google_venue.discover_source_url("venue query", "test-ground-123",
                {"espncricinfo.com", "www.espncricinfo.com"}),
                "https://www.espncricinfo.com/cricket/records/ground/test-ground-123")

    def test_google_uddg_redirect_parameter_is_unwrapped(self):
        href = "/url?sa=t&uddg=https%3A%2F%2Fwww.espncricinfo.com%2Fcricket%2Frecords%2Fground%2Ftest-ground-123"
        self.assertEqual(google_venue.clean_google_url(href, {"espncricinfo.com", "www.espncricinfo.com"}),
                         "https://www.espncricinfo.com/cricket/records/ground/test-ground-123")

    def test_discovery_raises_when_no_slug_match_is_found(self):
        html = '<a href="https://www.espncricinfo.com/cricket/records/ground/other-ground-9">Other</a>'
        with patch.object(google_venue, "fetch", return_value=html):
            with self.assertRaises(RuntimeError):
                google_venue.discover_source_url("venue query", "test-ground-123",
                    {"espncricinfo.com", "www.espncricinfo.com"})


if __name__ == "__main__":
    unittest.main()
