import unittest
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

        with self.assertRaisesRegex(RuntimeError, "no usable candidates"):
            google_cricbuzz_match_candidates(
                "Example Player", "2026-12-30", searcher=lambda _url: ""
            )

    def test_empty_google_results_raise_for_espn_profile_candidates(self):
        from scripts.fetch_google_player_histories import google_profile_candidates

        with self.assertRaisesRegex(RuntimeError, "no usable candidates"):
            google_profile_candidates("Example Player", searcher=lambda _url: "")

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
