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

    def test_extracts_current_cricinfo_profile_host_from_google_results(self):
        parser = GooglePlayerProfileParser()
        parser.feed(
            '<a href="https://www.cricinfo.com/cricketers/callum-vidler-1357426">'
            'Callum Vidler profile</a>'
        )
        self.assertEqual(len(parser.profiles), 1)
        self.assertEqual(parser.profiles[0]["url"],
                         "https://www.cricinfo.com/cricketers/callum-vidler-1357426")

    def test_google_profile_discovery_searches_current_cricinfo_domain(self):
        import urllib.parse
        from scripts.fetch_google_player_histories import google_profile_candidates

        captured = {}
        html = '<a href="https://www.cricinfo.com/cricketers/callum-vidler-1357426">Callum Vidler</a>'

        def searcher(url):
            captured["url"] = url
            return html

        candidates = google_profile_candidates("Callum Vidler", searcher=searcher)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(captured["url"]).query)["q"][0]
        self.assertIn("site:cricinfo.com/cricketers/", query)
        self.assertEqual(candidates[0]["player_id"], "1357426")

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


if __name__ == "__main__":
    unittest.main()
