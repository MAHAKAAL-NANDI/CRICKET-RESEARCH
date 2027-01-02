import json
import tempfile
import unittest
from pathlib import Path

from scripts.google_domain_research import (
    load_domains, missing_sections, run_sequential_domain_research,
)


class GoogleDomainResearchTests(unittest.TestCase):
    def test_whitelist_has_exactly_50_unique_domains(self):
        domains = load_domains()
        self.assertEqual(len(domains), 50)
        self.assertEqual(len(set(domains)), 50)

    def test_missing_sections_are_detected_without_promoting_search_evidence(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2027-01-02"},
            "teams": [{"name": "A", "players": [{"name": "P", "recent_matches": []}]},
                      {"name": "B", "players": [{"name": "Q", "recent_matches": []}]}],
            "squad_source": {"status": "pending"}, "official_playing_xi": {"status": "pending"},
            "h2h_last_5": [], "venue_last_10_matches": [], "ground_stats": {},
            "team_last_5": {}, "same_ground_last_5": {"by_team": {}},
        }
        self.assertIn("player_histories", missing_sections(data))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            calls = []
            def searcher(query):
                calls.append(query)
                return ["https://icc-cricket.com/match/example"]
            def fetcher(url, domain):
                self.assertEqual(domain, "icc-cricket.com")
                return {"url": url, "title": "Official match page", "text": "Page text",
                        "content_sha256": "abc123", "retrieved_at": "2027-01-02T00:00:00+00:00"}
            result = run_sequential_domain_research(
                research=data, searcher=searcher, page_fetcher=fetcher,
                research_path=root / "research.json", cache_path=root / "cache.json",
                max_domains=1, budget_seconds=100,
            )
            saved = json.loads((root / "research.json").read_text(encoding="utf-8"))
            cache = json.loads((root / "cache.json").read_text(encoding="utf-8"))
        self.assertTrue(calls)
        self.assertTrue(all(q.startswith("site:icc-cricket.com ") for q in calls))
        self.assertFalse(result["required_sections_complete"])
        self.assertFalse(saved["google_domain_research"]["report_data_promoted"])
        self.assertEqual(saved["teams"][0]["players"][0]["recent_matches"], [])
        self.assertTrue(saved["google_domain_research"]["evidence"])
        self.assertIn("google_missing_data_register", saved)
        self.assertTrue(cache["queries"])
        self.assertTrue(cache["pages"])

    def test_rejects_cross_domain_page_urls(self):
        from scripts.google_domain_research import _matches_domain
        self.assertFalse(_matches_domain("https://evil.test/?next=icc-cricket.com", "icc-cricket.com"))
        self.assertTrue(_matches_domain("https://www.icc-cricket.com/match/1", "icc-cricket.com"))

    def test_domain_budget_stops_sequential_loop(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2027-01-02"},
            "teams": [], "squad_source": {}, "official_playing_xi": {},
            "h2h_last_5": [], "venue_last_10_matches": [], "ground_stats": {},
            "team_last_5": {}, "same_ground_last_5": {"by_team": {}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ticks = iter([0, 0, 10, 10, 10, 10, 10, 10])
            def clock():
                return next(ticks, 10)
            result = run_sequential_domain_research(
                research=data, searcher=lambda _q: [], page_fetcher=lambda *_: {},
                research_path=root / "research.json", cache_path=root / "cache.json",
                max_domains=50, budget_seconds=1, clock=clock,
            )
        self.assertLessEqual(len(result["domains_checked"]), 1)


if __name__ == "__main__":
    unittest.main()
