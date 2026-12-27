import unittest
from unittest.mock import patch

from scripts.google_it_gap_fill import discover_squad_source_candidates, section_completeness, unwrap_google_result_url


class GoogleITSquadDiscoveryTests(unittest.TestCase):
    def test_google_candidates_are_separate_per_team_and_never_marked_verified(self):
        data = {
            "target_match": {
                "team_1": "Team A", "team_2": "Team B",
                "date": "2026-12-28", "competition": "T20 League",
            }
        }
        html = '<html><a href="https://www.cricbuzz.com/cricket-match-squads/123">Published squads</a></html>'
        with patch("scripts.google_it_gap_fill._google_search_html", return_value=html) as search:
            result = discover_squad_source_candidates(data, 0)
        self.assertEqual(search.call_count, 6)
        candidates = result["google_squad_source_candidates"]
        self.assertEqual({item["team"] for item in candidates}, {"Team A", "Team B"})
        self.assertTrue(all(item["status"] == "candidate_not_verified" for item in candidates))
        self.assertFalse(section_completeness(result)["squads"])

    def test_google_redirect_links_are_unwrapped_before_domain_validation(self):
        redirect = "https://www.google.com/url?q=https%3A%2F%2Fwww.cricbuzz.com%2Fcricket-match-squads%2F123"
        self.assertEqual(
            unwrap_google_result_url(redirect),
            "https://www.cricbuzz.com/cricket-match-squads/123",
        )

    def test_non_allowlisted_google_urls_are_not_saved_as_squad_candidates(self):
        data = {
            "target_match": {
                "team_1": "Team A", "team_2": "Team B",
                "date": "2026-12-28", "competition": "T20 League",
            }
        }
        html = '<html><a href="https://example.com/fake-squad">Fake roster</a></html>'
        with patch("scripts.google_it_gap_fill._google_search_html", return_value=html):
            result = discover_squad_source_candidates(data, 0)
        self.assertEqual(result["google_squad_source_candidates"], [])


if __name__ == "__main__":
    unittest.main()
