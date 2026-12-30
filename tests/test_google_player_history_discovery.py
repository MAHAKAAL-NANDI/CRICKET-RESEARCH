import unittest
from urllib.error import HTTPError
from unittest.mock import patch
from scripts.fetch_espncricinfo_statsguru_direct import GooglePlayerSearchParser, resolve_player_id


class GooglePlayerDiscoveryTests(unittest.TestCase):
    def test_extracts_exact_espn_profile_from_google_redirect(self):
        parser = GooglePlayerSearchParser()
        parser.feed('<a href="/url?q=https%3A%2F%2Fstats.espncricinfo.com%2Fci%2Fengine%2Fplayer%2F12345.html&sa=U">Shreyas Iyer profile</a>')
        self.assertEqual(parser.anchors, [{"id": "12345", "name": "Shreyas Iyer profile"}])

    def test_rejects_non_espn_host_even_when_path_looks_valid(self):
        parser = GooglePlayerSearchParser()
        parser.feed('<a href="https://evil.example/ci/engine/player/12345.html">Shreyas Iyer</a>')
        self.assertEqual(parser.anchors, [])

    def test_metadata_and_direct_lookup_failures_fall_through_to_google(self):
        with patch("scripts.fetch_espncricinfo_statsguru_direct.load_player_meta_rows",
                   side_effect=RuntimeError("metadata offline")), \
             patch("scripts.fetch_espncricinfo_statsguru_direct.fetch",
                   side_effect=RuntimeError("direct Statsguru unavailable")), \
             patch("scripts.fetch_espncricinfo_statsguru_direct.resolve_player_id_google",
                   return_value="12345") as google:
            self.assertEqual(resolve_player_id("Shreyas Iyer"), "12345")
            google.assert_called_once_with("Shreyas Iyer")

    def test_rejects_direct_untrusted_player_url(self):
        parser = GooglePlayerSearchParser()
        parser.feed('<a href="http://stats.espncricinfo.com/ci/engine/player/12345.html">Shreyas Iyer</a>')
        self.assertEqual(parser.anchors, [])


if __name__ == "__main__":
    unittest.main()


class GoogleCricbuzzDiscoveryFailClosedTests(unittest.TestCase):
    def test_empty_google_results_raise_for_cricbuzz_candidates(self):
        from scripts.fetch_google_player_histories import google_cricbuzz_match_candidates

        with self.assertRaisesRegex(RuntimeError, "search_empty_body"):
            google_cricbuzz_match_candidates(
                "Example Player", "2026-12-30", searcher=lambda _url: ""
            )

    def test_empty_google_results_raise_for_espn_profile_candidates(self):
        from scripts.fetch_google_player_histories import google_profile_candidates

        with self.assertRaisesRegex(RuntimeError, "search_empty_body"):
            google_profile_candidates("Example Player", searcher=lambda _url: "")

    def test_google_profile_rate_limit_is_classified(self):
        from scripts.fetch_google_player_histories import google_profile_candidates

        def limited(url):
            raise HTTPError(url, 429, "Too Many Requests", None, None)

        with self.assertRaisesRegex(RuntimeError, "search_blocked_429"):
            google_profile_candidates("Example Player", searcher=limited)

    def test_google_profile_consent_interstitial_is_classified(self):
        from scripts.fetch_google_player_histories import google_profile_candidates

        html = "<html><body>Before you continue to Google, consent required</body></html>"
        with self.assertRaisesRegex(RuntimeError, "search_challenge_consent"):
            google_profile_candidates("Example Player", searcher=lambda _url: html)

    def test_google_cricbuzz_rate_limit_is_classified(self):
        from scripts.fetch_google_player_histories import google_cricbuzz_match_candidates

        def limited(url):
            raise HTTPError(url, 429, "Too Many Requests", None, None)

        with self.assertRaisesRegex(RuntimeError, "search_blocked_429"):
            google_cricbuzz_match_candidates("Example Player", "2026-12-30", searcher=limited)

    def test_google_cricbuzz_challenge_interstitial_is_classified(self):
        from scripts.fetch_google_player_histories import google_cricbuzz_match_candidates

        html = "<html><body>Our systems have detected unusual traffic</body></html>"
        with self.assertRaisesRegex(RuntimeError, "search_challenge"):
            google_cricbuzz_match_candidates("Example Player", "2026-12-30", searcher=lambda _url: html)

    def test_google_history_merge_canonicalizes_known_source_and_rejects_unsourced_rows(self):
        from scripts.fetch_google_player_histories import merge_history_records

        valid = {
            "match_id": "cricsheet:123", "date": "2026-12-01", "opponent": "Team A vs Team B",
            "format": "T20", "gender": "male", "source": "https://cricsheet.org/downloads/all_json.zip",
            "source_name": "Cricket Australia official scorecard",
            "batting": {"runs": 4}, "bowling": {"status": "did_not_bowl"},
        }
        invalid = {
            "match_id": "unknown:123", "date": "2026-12-01", "opponent": "Team C vs Team D",
            "format": "T20", "gender": "male", "source": "https://unknown-scorecards.example/match/123",
            "batting": {"runs": 4}, "bowling": {"status": "did_not_bowl"},
        }
        rows = merge_history_records([valid, invalid], [], verified_at="2026-12-25T00:00:00Z")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_name"], "Cricsheet T20 archive")
        self.assertEqual(rows[0]["source_url"], valid["source"])
        self.assertEqual(rows[0]["match_date"], valid["date"])
        self.assertEqual(rows[0]["fetched_at"], "2026-12-25T00:00:00Z")

    def test_complete_verified_ten_rows_are_not_blocked_by_source_error(self):
        from scripts.fetch_google_player_histories import collection_failure_reason

        self.assertIsNone(collection_failure_reason(10, ["ESPNcricinfo HTTP 403"], "complete_last_10"))

    def test_short_career_is_ready_only_with_explicit_complete_audit(self):
        from scripts.fetch_google_player_histories import collection_failure_reason

        self.assertIsNone(collection_failure_reason(
            6, [], "complete_career_under_10", {"coverage_complete": True, "career_total": 6}
        ))

    def test_short_career_status_without_complete_audit_remains_blocked(self):
        from scripts.fetch_google_player_histories import collection_failure_reason

        reason = collection_failure_reason(6, [], "complete_career_under_10", {"coverage_complete": False})
        self.assertEqual(reason, "Only 6/10 verified T20-family records after Cricbuzz and ESPN Google searches.")

    def test_short_career_with_source_error_and_invalid_audit_remains_blocked(self):
        from scripts.fetch_google_player_histories import collection_failure_reason

        reason = collection_failure_reason(
            6, ["ESPNcricinfo: HTTP 403"], "complete_career_under_10", {"coverage_complete": False}
        )
        self.assertEqual(reason, "ESPNcricinfo: HTTP 403")

    def test_google_redirect_link_is_parsed_for_cricbuzz_candidate(self):
        from scripts.fetch_google_player_histories import google_cricbuzz_match_candidates

        html = (
            '<a href="/url?q=https%3A%2F%2Fwww.cricbuzz.com%2F'
            'player-match-performance%2Fmatch%2F12345%2Fplayer%2F678%2Fbatting'
            '&amp;sa=U">scorecard</a>'
        )
        candidates = google_cricbuzz_match_candidates(
            "Example Player", "2026-12-30", player_id="678",
            searcher=lambda _url: html,
        )
        self.assertEqual(candidates[0]["match_id"], "12345")
        self.assertEqual(candidates[0]["player_id"], "678")
