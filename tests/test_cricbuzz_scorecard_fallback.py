import unittest
from urllib.parse import quote

from scripts.fetch_google_player_histories import (
    GoogleCricbuzzPerformanceParser,
    google_cricbuzz_match_candidates,
)


class CricbuzzScorecardFallbackTests(unittest.TestCase):
    def parse(self, html):
        parser = GoogleCricbuzzPerformanceParser()
        parser.feed(html)
        return parser.matches

    def test_standard_scorecard_url_yields_match_id_without_player_id(self):
        html = '<a href="https://www.cricbuzz.com/live-cricket-scorecard/12345/team-a-v-team-b">scorecard</a>'
        found = self.parse(html)
        self.assertEqual(found[0]["match_id"], "12345")
        self.assertIsNone(found[0]["player_id"])

    def test_live_score_url_yields_match_id(self):
        found = self.parse('<a href="https://www.cricbuzz.com/live-cricket-score/23456/match-slug">match</a>')
        self.assertEqual(found[0]["match_id"], "23456")

    def test_performance_url_preserves_player_id(self):
        found = self.parse('<a href="https://www.cricbuzz.com/player-match-performance/match/34567/player/89/batting">performance</a>')
        self.assertEqual(found[0]["match_id"], "34567")
        self.assertEqual(found[0]["player_id"], "89")

    def test_google_redirect_to_scorecard_is_unwrapped(self):
        target = "https://www.cricbuzz.com/live-cricket-scorecard/45678/a-v-b"
        html = f'<a href="/url?q={quote(target, safe="")}&amp;sa=U">scorecard</a>'
        self.assertEqual(self.parse(html)[0]["match_id"], "45678")

    def test_absolute_google_redirect_to_scorecard_is_unwrapped(self):
        target = "https://www.cricbuzz.com/live-cricket-scorecard/56789/a-v-b"
        html = f'<a href="https://www.google.com/url?url={quote(target, safe="")}">scorecard</a>'
        self.assertEqual(self.parse(html)[0]["match_id"], "56789")

    def test_non_google_redirect_host_is_not_unwrapped(self):
        target = "https://www.cricbuzz.com/live-cricket-scorecard/67890/a-v-b"
        html = f'<a href="https://evil.example/url?q={quote(target, safe="")}">scorecard</a>'
        self.assertEqual(self.parse(html), [])

    def test_wrong_host_and_http_are_rejected(self):
        self.assertEqual(self.parse('<a href="https://cricbuzz.com.evil.example/live-cricket-scorecard/123/a">x</a>'), [])
        self.assertEqual(self.parse('<a href="http://www.cricbuzz.com/live-cricket-scorecard/123/a">x</a>'), [])

    def test_candidates_accept_scorecard_without_player_id(self):
        target = "https://www.cricbuzz.com/live-cricket-scorecard/78901/a-v-b"
        html = f'<a href="{target}">Example Player scorecard</a>'
        found = google_cricbuzz_match_candidates(
            "Example Player", "2026-12-30", searcher=lambda _url: html
        )
        self.assertEqual(found[0]["match_id"], "78901")
        self.assertIsNone(found[0]["player_id"])

    def test_duplicate_match_ids_are_deduplicated(self):
        html = (
            '<a href="https://www.cricbuzz.com/live-cricket-scorecard/89012/a">scorecard</a>'
            '<a href="https://www.cricbuzz.com/live-cricket-score/89012/a">match</a>'
        )
        self.assertEqual(len(self.parse(html)), 1)


if __name__ == "__main__":
    unittest.main()
