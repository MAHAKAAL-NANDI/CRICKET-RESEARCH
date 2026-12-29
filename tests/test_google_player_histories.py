import unittest
from pathlib import Path

from scripts.fetch_google_player_histories import (
    GooglePlayerProfileParser, ProfileIdentityParser, resolve_google_profile,
    collect_player_history,
)


class GooglePlayerHistoryDiscoveryTests(unittest.TestCase):
    def test_direct_script_bootstraps_repository_root_before_package_import(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" /
                  "fetch_google_player_histories.py").read_text(encoding="utf-8")
        self.assertLess(source.index("sys.path.insert(0, str(ROOT))"),
                        source.index("from scripts.fetch_espn_player_histories import"))

    def test_extracts_espn_profile_id_from_google_redirect(self):
        parser = GooglePlayerProfileParser()
        parser.feed(
            '<a href="/url?q=https%3A%2F%2Fwww.espncricinfo.com%2Fcricketers%2Fsample-player-12345">'
            'Sample Player profile</a>'
        )
        self.assertEqual(len(parser.profiles), 1)
        self.assertEqual(parser.profiles[0]["player_id"], "12345")
        self.assertEqual(parser.profiles[0]["slug"], "sample-player")

    def test_google_challenge_page_is_explicit_challenge_status(self):
        from scripts.fetch_google_player_histories import google_profile_candidates
        with self.assertRaisesRegex(RuntimeError, "search_challenge"):
            google_profile_candidates("Sample Player", searcher=lambda _url: "<html>unusual traffic recaptcha</html>")

    def test_google_consent_page_is_explicit_consent_challenge_status(self):
        from scripts.fetch_google_player_histories import google_profile_candidates
        with self.assertRaisesRegex(RuntimeError, "search_challenge_consent"):
            google_profile_candidates("Sample Player", searcher=lambda _url: "<html>Before you continue to Google consent required</html>")

    def test_google_empty_body_is_not_mistaken_for_zero_search_results(self):
        from scripts.fetch_google_player_histories import google_profile_candidates
        with self.assertRaisesRegex(RuntimeError, "search_empty_body"):
            google_profile_candidates("Sample Player", searcher=lambda _url: "")

    def test_google_http_429_is_explicitly_blocked(self):
        from scripts.fetch_google_player_histories import google_profile_candidates
        from urllib.error import HTTPError
        def searcher(_url):
            raise HTTPError("https://www.google.com/search", 429, "Too Many Requests", {}, None)
        with self.assertRaisesRegex(RuntimeError, "search_blocked_429"):
            google_profile_candidates("Sample Player", searcher=searcher)

    def test_profile_identity_is_checked_against_fetched_page(self):
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">'
            'Sample Player profile</a>'
        )
        def searcher(_url):
            return google_html
        def fetcher(url):
            self.assertIn("sample-player-12345", url)
            return '<html><head><title>Sample Player Profile - ESPNcricinfo</title></head></html>'
        profile = resolve_google_profile("Sample Player", searcher=searcher, fetcher=fetcher)
        self.assertEqual(profile["player_id"], "12345")

    def test_google_profile_discovery_repeats_distinct_queries_and_deduplicates(self):
        calls = []
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">'
            'Sample Player</a>'
        )
        def searcher(url):
            calls.append(url)
            return google_html
        from urllib.parse import parse_qs, urlsplit
        from scripts.fetch_google_player_histories import google_profile_candidates
        candidates = google_profile_candidates("Sample Player", searcher=searcher)
        queries = [parse_qs(urlsplit(url).query)["q"][0] for url in calls]
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(set(queries)), 3)
        self.assertEqual([item["player_id"] for item in candidates], ["12345"])

    def test_rejects_ambiguous_google_profile_candidates(self):
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-67890">Sample Player</a>'
        )
        with self.assertRaises(RuntimeError):
            resolve_google_profile(
                "Sample Player",
                searcher=lambda _url: google_html,
                fetcher=lambda _url: '<title>Sample Player Profile - ESPNcricinfo</title>',
            )

    def test_google_discovered_history_requires_real_scorecard_id(self):
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        )
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        matches_html = '''
        <table>
          <tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>
          <tr>
            <td><a href="https://www.espncricinfo.com/series/example/scorecard/98765/full-scorecard">Team A vs Team B</a></td>
            <td>34</td><td>1/20</td><td>10-Dec-2026</td><td>Ground</td><td>T20</td>
          </tr>
        </table>
        '''
        def fetcher(url):
            if url.endswith("/matches"):
                return matches_html
            return profile_html
        player = {"name": "Sample Player", "recent_matches": []}
        count = collect_player_history(
            player, "2026-12-28",
            searcher=lambda _url: google_html,
            fetcher=fetcher,
        )
        self.assertEqual(count, 1)
        self.assertEqual(player["recent_matches"][0]["match_id"], "espn_scorecard:98765")
        self.assertTrue(player["recent_matches"][0]["source"].startswith("https://"))
        self.assertEqual(player["history_verified_records"], 1)


    def test_zero_verified_scorecards_is_explicit_failure_not_empty_success(self):
        google_html = '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        empty_matches = '<table><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr></table>'
        def fetcher(url):
            return empty_matches if url.endswith("/matches") else profile_html
        with self.assertRaisesRegex(RuntimeError, "search_zero_verified_records"):
            collect_player_history({"name": "Sample Player", "recent_matches": []}, "2026-12-28",
                searcher=lambda _url: google_html, fetcher=fetcher)

    def test_google_refresh_does_not_downgrade_existing_verified_ten(self):
        google_html = '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        matches_html = '''
        <table><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>
        <tr><td><a href="https://www.espncricinfo.com/series/example/scorecard/98765/full-scorecard">Team A vs Team B</a></td>
        <td>34</td><td>1/20</td><td>20-Dec-2026</td><td>Ground</td><td>T20</td></tr></table>
        '''
        def fetcher(url):
            return matches_html if url.endswith("/matches") else profile_html
        existing = [{
            "match_id": f"espn_scorecard:{i}", "date": f"2026-12-{i:02d}",
            "match_date": f"2026-12-{i:02d}", "source_url": f"https://archive.example/{i}",
            "source": f"https://archive.example/{i}", "source_name": "Verified archive",
            "fetched_at": "2026-12-27T12:00:00Z",
            "format": "T20", "gender": "male", "opponent": f"Opponent {i}",
            "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"},
        } for i in range(1, 11)]
        player = {"name": "Sample Player", "recent_matches": existing,
                  "history_status": "verified_10_recent", "history_verified_records": 10}
        collect_player_history(player, "2026-12-28", searcher=lambda _url: google_html, fetcher=fetcher)
        self.assertEqual(player["history_status"], "verified_10_recent")
        self.assertEqual(len(player["recent_matches"]), 10)

    def test_google_discovered_womens_history_is_tagged_female(self):
        google_html = '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        matches_html = """
        <table><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>
        <tr><td><a href="https://www.espncricinfo.com/series/example/scorecard/98766/full-scorecard">SA W vs IND W</a></td>
        <td>34</td><td>1/20</td><td>10-Dec-2026</td><td>Ground</td><td>T20I</td></tr></table>
        """
        def fetcher(url):
            return matches_html if url.endswith("/matches") else profile_html
        player = {"name": "Sample Player", "recent_matches": []}
        collect_player_history(player, "2026-12-28", target_gender="female",
            searcher=lambda _url: google_html, fetcher=fetcher)
        self.assertEqual(player["recent_matches"][0]["gender"], "female")

if __name__ == "__main__":
    unittest.main()
