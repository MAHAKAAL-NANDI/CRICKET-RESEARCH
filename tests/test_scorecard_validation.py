import tempfile
import unittest
from pathlib import Path

from scripts.scorecard_validation import (
    ScorecardCache, canonicalize_url, cache_key, discovery_queries,
    is_scorecard_candidate, section_gates, telegram_delivery_allowed,
    validate_scorecard,
)


def innings(total=150, batter_runs=140, extras=None, legal_balls=120,
            overs="20.0", conceded=None):
    extras = extras or {"wides": 5, "no_balls": 5}
    return {
        "total_runs": total,
        "batters": [{"name": "Batter", "runs": batter_runs}],
        "extras": extras,
        "legal_balls": legal_balls,
        "bowlers": [{"name": "Bowler", "overs": overs,
                     "runs_conceded": conceded if conceded is not None else total - extras.get("byes", 0) - extras.get("legbyes", 0) - extras.get("penalty", 0)}],
    }


def valid_match():
    return {
        "match_id": "test:1", "format": "T20", "gender": "male",
        "result": "Side A won by 10 runs",
        "innings": [innings(), innings()],
    }


class ScorecardPipelineTests(unittest.TestCase):
    def test_canonical_url_strips_tracking_fragment_and_trailing_slash(self):
        self.assertEqual(
            canonicalize_url("https://ESPNcricinfo.com/scorecard/123/?utm_source=x&gclid=abc#summary"),
            "https://espncricinfo.com/scorecard/123",
        )
        self.assertEqual(
            cache_key("https://espncricinfo.com/scorecard/123?fbclid=x"),
            cache_key("https://espncricinfo.com/scorecard/123/"),
        )

    def test_sqlite_cache_deduplicates_permanent_completed_history(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = ScorecardCache(Path(directory) / "pages.sqlite")
            cache.put(
                "https://espncricinfo.com/scorecard/123/?utm_campaign=a",
                "<html>scorecard</html>", permanent=True, match_status="verified",
            )
            found = cache.get("https://espncricinfo.com/scorecard/123#tab")
            self.assertEqual(found["body"], "<html>scorecard</html>")
            self.assertEqual(found["source_url"], "https://espncricinfo.com/scorecard/123")
            self.assertEqual(found["cache_tier"], "completed_historical")
            self.assertIsNone(found["expires_at"])

    def test_permanent_cache_requires_a_finalized_match_status(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = ScorecardCache(Path(directory) / "pages.sqlite")
            for status in (None, "live", "rain_delayed", "rejected", "pending"):
                with self.subTest(status=status):
                    with self.assertRaisesRegex(ValueError, "finalized status"):
                        cache.put(
                            "https://espncricinfo.com/scorecard/123", "page",
                            permanent=True, match_status=status,
                        )

    def test_transient_cache_requires_ttl_and_expires_as_a_miss(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = ScorecardCache(Path(directory) / "pages.sqlite")
            url = "https://espncricinfo.com/scorecard/123"
            with self.assertRaisesRegex(ValueError, "positive ttl_seconds"):
                cache.put(url, "live page", permanent=False)
            cache.put(url, "live page", permanent=False, ttl_seconds=300)
            self.assertEqual(cache.get(url)["cache_tier"], "transient")
            with cache._connect() as db:
                db.execute(
                    "UPDATE fetched_pages SET expires_at=? WHERE cache_key=?",
                    ("2000-01-01T00:00:00+00:00", cache_key(url)),
                )
            self.assertIsNone(cache.get(url))
            with cache._connect() as db:
                self.assertIsNone(db.execute(
                    "SELECT 1 FROM fetched_pages WHERE cache_key=?", (cache_key(url),)
                ).fetchone())

    def test_uncacheable_live_or_unparsed_page_bypasses_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = ScorecardCache(Path(directory) / "pages.sqlite")
            url = "https://espncricinfo.com/scorecard/live"
            self.assertIsNone(cache.put(url, "unparsed", permanent=False, cacheable=False))
            self.assertIsNone(cache.get(url))

    def test_cache_migrates_existing_foundation_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite"
            import sqlite3
            with sqlite3.connect(path) as db:
                db.execute("""CREATE TABLE fetched_pages (
                    cache_key TEXT PRIMARY KEY, canonical_url TEXT NOT NULL,
                    fetched_at TEXT NOT NULL, http_status INTEGER NOT NULL,
                    content_type TEXT NOT NULL, body TEXT NOT NULL
                )""")
                db.execute(
                    "INSERT INTO fetched_pages VALUES (?, ?, ?, ?, ?, ?)",
                    ("legacy-key", "https://espncricinfo.com/scorecard/old",
                     "2025-01-01T00:00:00+00:00", 200, "text/html", "old body"),
                )
            ScorecardCache(path)
            with sqlite3.connect(path) as db:
                columns = {row[1] for row in db.execute("PRAGMA table_info(fetched_pages)")}
                legacy_rows = db.execute(
                    "SELECT COUNT(*) FROM fetched_pages WHERE cache_key='legacy-key'"
                ).fetchone()[0]
            self.assertTrue({"cache_tier", "match_status", "expires_at"}.issubset(columns))
            self.assertEqual(legacy_rows, 0)

    def test_query_templates_cover_venue_players_and_h2h(self):
        queries = discovery_queries("Eden Park", 2026, ["Player One"], "Side A", "Side B")
        self.assertTrue(any('"Eden Park" "full scorecard" T20 2026' in q for q in queries))
        self.assertTrue(any('"Player One" T20 batting bowling' in q for q in queries))
        self.assertTrue(any('"Side A" vs "Side B" T20 head to head' in q for q in queries))

    def test_current_cricinfo_host_is_an_approved_scorecard_candidate(self):
        self.assertTrue(is_scorecard_candidate(
            "https://www.cricinfo.com/series/x/match/123/example-123/full-scorecard"
        ))

    def test_candidate_filter_rejects_news_and_commentary(self):
        self.assertTrue(is_scorecard_candidate("https://www.espncricinfo.com/series/x/match/123/full-scorecard"))
        self.assertFalse(is_scorecard_candidate("https://www.espncricinfo.com/news/example"))
        self.assertFalse(is_scorecard_candidate("https://example.com/full-scorecard/123"))

    def test_standard_completed_t20_reconciles(self):
        result = validate_scorecard(valid_match(), "https://www.espncricinfo.com/scorecard/123?utm_source=google")
        self.assertEqual(result["validation_status"], "verified")
        self.assertEqual(result["source_url"], "https://www.espncricinfo.com/scorecard/123")
        self.assertTrue(result["fetched_at"])

    def test_dls_is_explicitly_verified_not_rejected(self):
        match = valid_match()
        match["dls_applied"] = True
        match["result"] = "Side A won by 8 runs (DLS method)"
        self.assertEqual(validate_scorecard(match, "https://cricbuzz.com/scorecard/123")["validation_status"], "dls_verified")

    def test_abandoned_no_result_is_explicitly_excluded(self):
        match = valid_match()
        match["result"] = "No result - match abandoned"
        self.assertEqual(validate_scorecard(match, "https://cricbuzz.com/scorecard/123")["validation_status"], "excluded_no_result")

    def test_broken_or_incomplete_scorecard_is_rejected_with_parse_reason(self):
        match = valid_match()
        match["innings"][0]["extras"]["wides"] = 20
        result = validate_scorecard(match, "https://cricbuzz.com/scorecard/123")
        self.assertEqual(result["validation_status"], "rejected")
        self.assertIn("batter runs plus extras", result["validation_reason"])

    def test_bowler_over_reconciliation_is_required(self):
        match = valid_match()
        match["innings"][0]["bowlers"][0]["overs"] = "19.5"
        result = validate_scorecard(match, "https://cricbuzz.com/scorecard/123")
        self.assertEqual(result["validation_status"], "rejected")
        self.assertIn("bowler overs", result["validation_reason"])

    def test_base_six_split_bowler_overs_exact_rollover(self):
        match = valid_match()
        for inn in match["innings"]:
            inn["legal_balls"] = 36
            inn["bowlers"] = [
                {"name": "Bowler A", "overs": "3.4", "runs_conceded": 75},
                {"name": "Bowler B", "overs": "2.2", "runs_conceded": 75},
            ]
        result = validate_scorecard(match, "https://cricbuzz.com/scorecard/123")
        self.assertEqual(result["validation_status"], "verified")

    def test_base_six_full_twenty_over_split_across_six_bowlers(self):
        match = valid_match()
        figures = ("4.0", "4.0", "3.5", "3.4", "2.3", "2.0")
        for inn in match["innings"]:
            inn["legal_balls"] = 120
            inn["bowlers"] = [
                {"name": f"Bowler {index}", "overs": overs,
                 "runs_conceded": 150 if index == 0 else 0}
                for index, overs in enumerate(figures)
            ]
        result = validate_scorecard(match, "https://cricbuzz.com/scorecard/123")
        self.assertEqual(result["validation_status"], "verified")

    def test_invalid_ball_digit_in_split_overs_is_rejected(self):
        match = valid_match()
        for inn in match["innings"]:
            inn["legal_balls"] = 36
            inn["bowlers"] = [
                {"name": "Bowler A", "overs": "3.4", "runs_conceded": 70},
                {"name": "Bowler B", "overs": "2.6", "runs_conceded": 70},
            ]
        result = validate_scorecard(match, "https://cricbuzz.com/scorecard/123")
        self.assertEqual(result["validation_status"], "rejected")
        self.assertIn("more than five balls", result["validation_reason"])

    def test_venue_success_does_not_open_other_section_gates_or_telegram(self):
        statuses = {
            "venue_scorecards": {"complete": True, "validation_status": "verified"},
            "player_histories": {"complete": False, "validation_status": "needs_review"},
            "h2h": {"complete": False, "validation_status": "needs_review"},
            "team_form": {"complete": False, "validation_status": "needs_review"},
        }
        gates = section_gates(statuses)
        self.assertTrue(gates["venue_scorecards"])
        self.assertFalse(gates["player_histories"])
        self.assertFalse(gates["h2h"])
        self.assertFalse(gates["team_form"])
        self.assertFalse(telegram_delivery_allowed(statuses))

    def test_telegram_opens_only_when_every_section_is_verified(self):
        statuses = {
            name: {"complete": True, "validation_status": "verified"}
            for name in ("venue_scorecards", "player_histories", "h2h", "team_form")
        }
        self.assertTrue(telegram_delivery_allowed(statuses))
        statuses["player_histories"]["complete"] = False
        self.assertFalse(telegram_delivery_allowed(statuses))

    def test_production_telegram_step_requires_passed_report_gate(self):
        workflow = Path(".github/workflows/build-report.yml").read_text(encoding="utf-8")
        telegram_step = workflow[workflow.index("- name: Send exact-format report image to Telegram"):]
        telegram_condition = telegram_step.split("run: |", 1)[0]
        self.assertIn("github.ref == 'refs/heads/main'", telegram_condition)
        self.assertIn("steps.report_gate.outputs.ready == 'true'", telegram_condition)
        self.assertIn("steps.delivery.outputs.send == 'true'", telegram_condition)


if __name__ == "__main__":
    unittest.main()
