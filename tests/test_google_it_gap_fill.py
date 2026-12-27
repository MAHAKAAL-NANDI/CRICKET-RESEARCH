import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.google_it_gap_fill import _valid_squad, discover_squad_source_candidates, runtime_budget_exhausted, section_completeness, unwrap_google_result_url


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

    def test_google_gap_fill_requests_continuation_before_runner_limit(self):
        self.assertFalse(runtime_budget_exhausted(100.0, 18000, now=18099.0))
        self.assertTrue(runtime_budget_exhausted(100.0, 18000, now=18100.0))
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "research-only.yml").read_text(encoding="utf-8")
        self.assertIn('resume_google_gap_fill:', workflow)
        self.assertIn('GOOGLE_IT_MAX_RUNTIME_SECONDS: "18000"', workflow)
        self.assertIn('gh workflow run research-only.yml', workflow)
        self.assertIn('-f resume_google_gap_fill=true', workflow)
        self.assertIn("needs.research.outputs.google_it_continuation != 'true'", workflow)
        self.assertLess(
            workflow.index("Persist search cursor and derived metrics before continuation"),
            workflow.index("Dispatch continuation without repeating initial source collection"),
        )

    def test_google_redirect_links_are_unwrapped_before_domain_validation(self):
        redirect = "https://www.google.com/url?q=https%3A%2F%2Fwww.cricbuzz.com%2Fcricket-match-squads%2F123"
        self.assertEqual(
            unwrap_google_result_url(redirect),
            "https://www.cricbuzz.com/cricket-match-squads/123",
        )

    def test_squad_section_requires_fetched_and_verified_source_evidence_for_both_teams(self):
        key = "Team A|Team B|2026-12-28"
        players = {
            "Team A": [f"A{i}" for i in range(11)],
            "Team B": [f"B{i}" for i in range(11)],
        }
        data = {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-28"},
            "squad_source": {"fixture_key": key, "status": "published_match_squads"},
            "teams": [{"name": team, "players": [{"name": name} for name in players[team]]}
                      for team in ("Team A", "Team B")],
            "published_squads": {
                "fixture_key": key, "status": "published_match_squads", "teams": players,
                "sources": {team: "https://www.cricbuzz.com/cricket-match-squads/123"
                            for team in ("Team A", "Team B")},
                "verification": {team: {"status": "fixture_supplied_source"}
                                 for team in ("Team A", "Team B")},
            },
        }
        self.assertFalse(_valid_squad(data))
        for team in ("Team A", "Team B"):
            data["published_squads"]["verification"][team] = {"status": "verified_published_squad"}
        self.assertTrue(_valid_squad(data))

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
