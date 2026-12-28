import json
import tempfile
import unittest
from pathlib import Path

from scripts.google_domain_research import load_domains, run_sequential_domain_search


class SequentialGoogleDomainResearchTests(unittest.TestCase):
    def test_approved_whitelist_has_exactly_50_unique_domains(self):
        domains = load_domains()
        self.assertEqual(len(domains), 50)
        self.assertEqual(len(set(domains)), 50)

    def test_queries_are_scoped_to_each_domain_and_persist_evidence_and_register(self):
        research = {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-28"},
            "teams": [{"name": "Team A", "players": [{"name": "Player A"}]},
                      {"name": "Team B", "players": [{"name": "Player B"}]}],
            "squad_source": {"status": "unverified_source"},
            "official_playing_xi": {"status": "pending"},
            "h2h_last_5": [], "venue_last_10_matches": [], "ground_stats": {},
            "team_last_5": {}, "same_ground_last_5": {"by_team": {}},
        }
        queries = []

        def searcher(query):
            queries.append(query)
            return [{"title": "Search title", "snippet": "Search snippet",
                     "url": "https://example.org/scorecard"}]

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = run_sequential_domain_search(
                research=research,
                query_plan={"h2h_last_5": ["Team A Team B T20 scorecards"],
                            "player:Team A:Player A": ["Player A T20 history"]},
                searcher=searcher, research_path=root / "research.json",
                cache_path=root / "cache.json", max_domains=1,
            )
            saved = json.loads((root / "research.json").read_text(encoding="utf-8"))
            cache = json.loads((root / "cache.json").read_text(encoding="utf-8"))
        self.assertTrue(queries)
        self.assertTrue(all(query.startswith("site:") for query in queries))
        self.assertEqual(len(queries), 2)
        self.assertEqual(len(saved["google_search_only"]["evidence"]), 2)
        self.assertIn("google_missing_data_register", saved)
        self.assertEqual(len(cache), 2)
        self.assertEqual(len(result["domains_checked"]), 1)
        self.assertFalse(result["required_sections_complete"])


if __name__ == "__main__":
    unittest.main()
