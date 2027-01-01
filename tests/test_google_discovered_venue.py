import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "fetch_google_discovered_venue.py"
SPEC = importlib.util.spec_from_file_location("google_venue", MODULE_PATH)
google_venue = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(google_venue)


class GoogleDiscoveredVenueTests(unittest.TestCase):
    def test_empty_google_discovery_is_not_a_readiness_gate(self):
        from importlib.util import spec_from_file_location
        validator_path = Path(__file__).resolve().parents[1] / "scripts" / "validate_research_ready.py"
        spec = spec_from_file_location("research_ready", validator_path)
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        stale_rows = [{"date": "2025-01-01"} for _ in range(10)]
        status = google_venue.resolve_discovery_status([], [], "")
        data = {"google_discovered_venue_status": status,
                "google_discovered_venue_source_urls": [],
                "venue_last_10_matches": stale_rows}
        self.assertEqual(status, "empty_discovery")
        readiness_ok, reason = validator.validate_google_venue_discovery(data)
        self.assertTrue(readiness_ok, reason)

    def test_primary_collector_rows_do_not_require_google_discovery(self):
        from importlib.util import spec_from_file_location
        validator_path = Path(__file__).resolve().parents[1] / "scripts" / "validate_research_ready.py"
        spec = spec_from_file_location("research_ready", validator_path)
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        data = {"google_discovered_venue_status": "empty_discovery",
                "google_discovered_venue_source_urls": [],
                "venue_last_10_matches": [{"date": "2025-01-01"} for _ in range(10)]}
        ok, reason = validator.validate_google_venue_discovery(data)
        self.assertTrue(ok, reason)

    def test_google_credited_row_must_match_both_canonical_urls(self):
        from importlib.util import spec_from_file_location
        validator_path = Path(__file__).resolve().parents[1] / "scripts" / "validate_research_ready.py"
        spec = spec_from_file_location("research_ready", validator_path)
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        data = {"google_discovered_venue_status": "success",
                "google_discovered_venue_source_urls": ["https://primecaptain.com/results"],
                "venue_last_10_matches": [{"google_discovered": True,
                    "source": "https://primecaptain.com/results",
                    "source_url": "https://primecaptain.com/totals"}]}
        ok, reason = validator.validate_google_venue_discovery(data)
        self.assertFalse(ok)
        self.assertIn("absent", reason)

    def test_consent_and_captcha_html_are_blocked_challenges(self):
        for html in ("<html><body>Before you continue to Google</body></html>",
                     "<html><body>Our systems have detected unusual traffic <div class='g-recaptcha'></div></body></html>"):
            with patch.object(google_venue, "fetch", return_value=html):
                with self.assertRaises(google_venue.DiscoveryError) as caught:
                    google_venue.discover_source_url("exact query", "venue-slug", {"primecaptain.com"})
            self.assertEqual(caught.exception.status, "blocked_or_challenge")

    def test_exact_zero_hits_alias_retry_hits_and_logs_both_funnels(self):
        exact = "<html><body><a href='https://example.org/other'>other</a></body></html>"
        alias = '<html><body><a href="https://primecaptain.com/cricket/records/venues-grounds/venue-slug/twenty20-internationals-1/">Venue</a></body></html>'
        attempts = []
        with patch.object(google_venue, "fetch", side_effect=[exact, alias]):
            found = google_venue.discover_source_url("exact quoted query", "venue-slug",
                {"primecaptain.com"}, alias_query="broad venue alias", attempts=attempts)
        self.assertIn("venue-slug", found)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0]["canonical_url_count"], 0)
        self.assertEqual(attempts[1]["canonical_url_count"], 1)

    def test_zero_hits_after_alias_retry_is_empty_discovery(self):
        html = "<html><body><a href='https://example.org/other'>other</a></body></html>"
        with patch.object(google_venue, "fetch", return_value=html):
            with self.assertRaises(google_venue.DiscoveryError) as caught:
                google_venue.discover_source_url("exact", "venue-slug", {"primecaptain.com"},
                                                  alias_query="broad")
        self.assertEqual(caught.exception.status, "empty_discovery")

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

    def test_venue_filter_accepts_only_target_gender_for_t20_family(self):
        female = {
            "date": "2025-01-01", "teams": "Wellington Women vs Otago Women",
            "score": "150/5 vs 140/8", "result": "Wellington Women won by 10 runs",
            "venue": "Cello Basin Reserve, Wellington", "format": "T20",
            "gender": "female", "source": "https://scores.example/match",
            "source_url": "https://scores.example/scorecard",
        }
        self.assertTrue(google_venue.is_eligible_t20_venue_row(
            female, "Basin Reserve, Wellington", "2025-12-31", "female"
        ))
        self.assertFalse(google_venue.is_eligible_t20_venue_row(
            female, "Basin Reserve, Wellington", "2025-12-31", "male"
        ))
        missing_gender = dict(female)
        missing_gender.pop("gender")
        self.assertFalse(google_venue.is_eligible_t20_venue_row(
            missing_gender, "Basin Reserve, Wellington", "2025-12-31", "female"
        ))

    def test_womens_team_aliases_match_same_ground_appearances(self):
        rows = [
            {"date": f"2025-01-{i:02d}", "teams": teams, "score": "150/5 vs 140/8"}
            for i, teams in enumerate(
                ["Wellington Women vs Otago Women", "Wellington Blaze Women vs Auckland Women",
                 "Wellington Women vs Canterbury Women", "Wellington Blaze Women vs Central Districts Women",
                 "Wellington Women vs Northern Districts Women"],
                1,
            )
        ]
        by_team = google_venue.build_same_ground_by_team(
            rows, ["Wellington Blaze", "Otago Sparks"]
        )
        self.assertEqual(len(by_team["Wellington Blaze"]), 5)
        self.assertEqual(len(by_team["Otago Sparks"]), 1)
        self.assertEqual(by_team["Wellington Blaze"][0]["opponent"], "Northern Districts Women")

    def test_venue_filter_excludes_duckworth_lewis_and_dls_results(self):
        for result in ("Team A won by D/L method", "Team A won by Duckworth-Lewis-Stern",
                       "Team A won by DLS revised target"):
            row = {
                "date": "2025-01-01", "teams": "Team A vs Team B",
                "score": "150/5 vs 140/8", "result": result,
                "venue": "Basin Reserve", "format": "T20", "gender": "female",
                "source": "https://scores.example/results",
                "source_url": "https://scores.example/scorecard",
            }
            self.assertFalse(google_venue.is_eligible_t20_venue_row(
                row, "Basin Reserve", "2025-12-31", "female"
            ))

    def test_basin_sponsor_alias_resolves_to_primecaptain_ground_slug(self):
        self.assertEqual(
            google_venue.venue_slug("Cello Basin Reserve, Wellington"),
            "nz-basin-reserve-wellington",
        )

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


    def test_collect_rows_preserves_womens_t20i_provenance(self):
        results = """
        <table><tr><th>Team 1</th><th>Team 2</th><th>Winner</th><th>Margin</th><th>Ground</th><th>Match Date</th></tr>
        <tr><td>New Zealand Women</td><td>England Women</td><td>New Zealand Women</td><td>5 wickets</td><td>Wellington</td><td>Jan 7, 2024</td></tr>
        </table>
        """
        totals = """
        <table><tr><th>Team</th><th>Score</th><th>Overs</th><th>Inns</th><th>Opposition</th><th>Match Date</th></tr>
        <tr><td>New Zealand Women</td><td>130/5</td><td>20.0</td><td>1</td><td>v England Women</td><td>Jan 7, 2024</td></tr>
        <tr><td>England Women</td><td>125/8</td><td>20.0</td><td>2</td><td>v New Zealand Women</td><td>Jan 7, 2024</td></tr>
        </table>
        """
        with patch.object(google_venue, "fetch", side_effect=[results, totals]):
            rows = google_venue.collect_rows(
                "https://primecaptain.com/results", "https://primecaptain.com/totals",
                "Cello Basin Reserve, Wellington", "2026-12-31",
                "T20I", "female", "Women's Twenty20 Internationals",
            )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["gender"], "female")
        self.assertEqual(rows[0]["competition"], "Women's Twenty20 Internationals")
        self.assertTrue(google_venue.is_eligible_t20_venue_row(
            rows[0], "Basin Reserve, Wellington", "2026-12-31", "female"
        ))

    def test_google_is_skipped_only_for_ten_verified_primary_scorecards(self):
        rows = []
        for index in range(10):
            rows.append({
                "date": f"2026-01-{index + 1:02d}",
                "teams": f"Team {index} vs Opponent {index}",
                "score": "150/5 vs 140/8",
                "result": f"Team {index} won by 10 runs",
                "venue": "Sydney Cricket Ground",
                "format": "T20",
                "gender": "male",
                "source": "https://scores.example/results",
                "source_url": "https://scores.example/scorecard",
                "match_id": f"primary-{index}",
                "validation_status": "verified",
                "scorecard_verified": True,
            })
        self.assertTrue(google_venue.primary_venue_sample_complete(
            rows, "Sydney Cricket Ground", "2026-12-31"
        ))
        rows[0]["validation_status"] = "aggregate_summary_not_scorecard_reconciled"
        self.assertFalse(google_venue.primary_venue_sample_complete(
            rows, "Sydney Cricket Ground", "2026-12-31"
        ))


if __name__ == "__main__":
    unittest.main()
