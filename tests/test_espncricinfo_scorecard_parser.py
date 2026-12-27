import tempfile
import unittest
from pathlib import Path

from scripts.scorecard_validation import ScorecardCache
from scripts.espncricinfo_scorecard_parser import (
    cache_finalized_scorecard,
    parse_espncricinfo_scorecard,
    validate_espncricinfo_html,
    _extract_innings,
)


FIXTURES = Path(__file__).parent / "fixtures" / "espncricinfo"
STANDARD_URL = (
    "https://www.espncricinfo.com/series/men-s-t20-asia-cup-2025-1496919/"
    "india-vs-pakistan-6th-match-group-a-1496925/full-scorecard"
)
DLS_URL = (
    "https://www.espncricinfo.com/series/india-in-sri-lanka-2024-1442984/"
    "sri-lanka-vs-india-2nd-t20i-1442988/full-scorecard"
)
NO_RESULT_URL = (
    "https://www.espncricinfo.com/series/west-indies-in-india-2026-27-1529215/"
    "india-vs-west-indies-5th-t20i-1529234/full-scorecard"
)


def read_fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


class ESPNcricinfoParserTests(unittest.TestCase):
    def test_real_standard_t20_fixture_extracts_and_reconciles(self):
        html = read_fixture("india-pakistan-asia-cup-2025.html")
        parsed = parse_espncricinfo_scorecard(html, STANDARD_URL)
        self.assertNotIn("parser_error", parsed)
        self.assertEqual(parsed["match_id"], "1496925")
        self.assertEqual(parsed["format"], "T20")
        self.assertEqual(len(parsed["innings"]), 2)
        self.assertEqual(parsed["innings"][0]["total_runs"], 127)
        self.assertEqual(parsed["innings"][1]["total_runs"], 131)
        result = validate_espncricinfo_html(html, STANDARD_URL)
        self.assertEqual(result["validation_status"], "verified", result)
        self.assertEqual(result["source"], result["source_url"])
        self.assertTrue(result["source"].startswith("https://www.espncricinfo.com/"))
        self.assertEqual(result["venue_id"], "392627")
        self.assertEqual(result["venue_slug"], "dubai-international-cricket-stadium")
        self.assertEqual(result["match_date"], "2025-09-14")
        self.assertEqual(result["match_format"], "T20")
        self.assertEqual(result["match_gender"], "male")
        self.assertEqual(
            {(team["team_id"], team["team_slug"]) for team in parse_espncricinfo_scorecard(html, STANDARD_URL)["teams"]},
            {("6", "india"), ("7", "pakistan")},
        )
        self.assertEqual(
            {(inning["team_id"], inning["team_slug"]) for inning in parsed["innings"]},
            {("6", "india"), ("7", "pakistan")},
        )

    def test_dnb_rows_are_excluded_and_dls_is_verified(self):
        html = read_fixture("sri-lanka-india-dls-2024.html")
        parsed = parse_espncricinfo_scorecard(html, DLS_URL)
        self.assertNotIn("parser_error", parsed)
        self.assertTrue(parsed["dls_applied"])
        self.assertEqual(parsed["dls_target_note"], "Revised DLS Target - 78 runs in 8 overs")
        for innings in parsed["innings"]:
            self.assertTrue(all(row["runs"] >= 0 for row in innings["batters"]))
            self.assertFalse(any(row["status"].upper() == "DNB" for row in innings["batters"]))
        result = validate_espncricinfo_html(html, DLS_URL)
        self.assertEqual(result["validation_status"], "dls_verified", result)

    def test_real_no_result_fixture_is_excluded_without_inventing_two_innings(self):
        html = read_fixture("india-west-indies-no-result-2026.html")
        parsed = parse_espncricinfo_scorecard(html, NO_RESULT_URL)
        self.assertNotIn("parser_error", parsed)
        self.assertEqual(parsed["innings"], [])
        result = validate_espncricinfo_html(html, NO_RESULT_URL)
        self.assertEqual(result["validation_status"], "excluded_no_result")

    def test_requested_match_id_and_slug_are_both_enforced(self):
        html = read_fixture("india-pakistan-asia-cup-2025.html")
        wrong_id = STANDARD_URL.replace("1496925", "1496926")
        wrong_slug = STANDARD_URL.replace("india-vs-pakistan-6th-match-group-a", "other-match")
        self.assertIn("match objectId", parse_espncricinfo_scorecard(html, wrong_id)["parser_error"])
        self.assertIn("match slug", parse_espncricinfo_scorecard(html, wrong_slug)["parser_error"])

    def test_visible_html_total_mismatch_fails_closed(self):
        html = read_fixture("india-pakistan-asia-cup-2025.html")
        damaged = html.replace("127/9", "126/9")
        result = validate_espncricinfo_html(damaged, STANDARD_URL)
        self.assertEqual(result["validation_status"], "rejected")
        self.assertIn("visible HTML", result["validation_reason"])

    def test_missing_structured_or_visible_title_is_rejected_and_never_cached(self):
        html = read_fixture("india-pakistan-asia-cup-2025.html")
        cases = (
            html.replace('"title":"6th Match, Group A"', '"title":""'),
            html.replace("<title>IND vs PAK Cricket Scorecard, 6th Match, Group A at Dubai, September 14, 2025</title>", ""),
        )
        for damaged in cases:
            result = validate_espncricinfo_html(damaged, STANDARD_URL)
            self.assertEqual(result["validation_status"], "rejected", result)
            self.assertIn("title", result["validation_reason"].lower())
            with tempfile.TemporaryDirectory() as directory:
                cache = ScorecardCache(Path(directory) / "scorecards.sqlite")
                self.assertIsNone(cache_finalized_scorecard(cache, damaged, STANDARD_URL))
                self.assertIsNone(cache.get(STANDARD_URL))

    def test_missing_or_malformed_next_data_fails_closed(self):
        for html in ("<html><title>scorecard</title></html>",
                     '<script id="__NEXT_DATA__" type="application/json">{broken}</script>'):
            result = validate_espncricinfo_html(html, STANDARD_URL)
            self.assertEqual(result["validation_status"], "rejected")
            self.assertIn("parser_error", result["validation_reason"])

    def test_byes_and_legbyes_are_not_charged_to_bowler(self):
        from scripts.scorecard_validation import validate_scorecard
        match = {
            "match_id": "extras:1", "format": "T20", "gender": "male",
            "result": "Side A won by 1 run",
            "innings": [
                {
                    "total_runs": 100, "batters": [{"name": "Batter", "runs": 90}],
                    "extras": {"byes": 3, "legbyes": 2, "wides": 3, "no_balls": 2, "penalty": 0},
                    "legal_balls": 6,
                    "bowlers": [{"name": "Bowler", "overs": "1.0", "runs_conceded": 95}],
                },
                {
                    "total_runs": 99, "batters": [{"name": "Batter", "runs": 89}],
                    "extras": {"byes": 3, "legbyes": 2, "wides": 3, "no_balls": 2, "penalty": 0},
                    "legal_balls": 6,
                    "bowlers": [{"name": "Bowler", "overs": "1.0", "runs_conceded": 94}],
                },
            ],
        }
        result = validate_scorecard(match, STANDARD_URL)
        self.assertEqual(result["validation_status"], "verified", result)

    def test_retired_hurt_zero_ball_row_is_kept_and_absent_hurt_is_skipped(self):
        innings = _extract_innings([{
            "runs": 12, "wickets": 0, "balls": 6, "target": 0,
            "totalOvers": 1, "byes": 0, "legbyes": 0, "wides": 0,
            "noballs": 0, "penalties": 0,
            "inningBatsmen": [
                {"player": {"name": "Retired Hurt Batter"}, "battedType": "yes",
                 "runs": 0, "balls": 0, "dismissalText": None},
                {"player": {"name": "Absent Hurt Batter"}, "battedType": "ABSENT HURT",
                 "runs": None, "balls": None},
                {"player": {"name": "Not Out Batter"}, "battedType": "yes",
                 "runs": 12, "balls": 6, "dismissalText": {"long": "not out"}},
            ],
            "inningBowlers": [
                {"player": {"name": "Bowler"}, "balls": 6, "conceded": 12}
            ],
        }])
        self.assertEqual([row["name"] for row in innings[0]["batters"]],
                         ["Retired Hurt Batter", "Not Out Batter"])
        self.assertEqual(innings[0]["batters"][0]["balls"], 0)

    def test_permanent_cache_write_requires_finalized_validation_status(self):
        html = read_fixture("india-pakistan-asia-cup-2025.html")
        with tempfile.TemporaryDirectory() as directory:
            cache = ScorecardCache(Path(directory) / "scorecards.sqlite")
            damaged = html.replace("127/9", "126/9")
            rejected = {"validation_status": "verified"}  # caller-supplied status must not override parser validation
            self.assertIsNone(cache_finalized_scorecard(cache, damaged, STANDARD_URL, rejected))
            self.assertIsNone(cache.get(STANDARD_URL))
            verified = validate_espncricinfo_html(html, STANDARD_URL)
            self.assertEqual(verified["validation_status"], "verified")
            self.assertIsNotNone(cache_finalized_scorecard(cache, html, STANDARD_URL, verified))
            self.assertEqual(cache.get(STANDARD_URL)["match_status"], "verified")


if __name__ == "__main__":
    unittest.main()
