import json
import tempfile
import unittest
from pathlib import Path

from scripts.google_domain_research import (
    build_query_plan, run_sequential_domain_research,
)


def _squad_research(player_count):
    players_a = [{"name": f"Player A{i:02d}", "recent_matches": []} for i in range(player_count // 2 + player_count % 2)]
    players_b = [{"name": f"Player B{i:02d}", "recent_matches": []} for i in range(player_count // 2)]
    return {
        "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2027-01-02", "venue": "Ground"},
        "teams": [{"name": "Team A", "players": players_a}, {"name": "Team B", "players": players_b}],
        "squad_source": {}, "official_playing_xi": {},
        "h2h_last_5": [], "venue_last_10_matches": [], "ground_stats": {},
        "team_last_5": {}, "same_ground_last_5": {"by_team": {}},
    }


class GoogleDomainRegressionTests(unittest.TestCase):
    def test_every_squad_player_is_present_in_the_player_history_plan(self):
        research = _squad_research(37)
        queries = build_query_plan(research)["player_histories"]
        self.assertEqual(len(queries), 10)
        for team in research["teams"]:
            for player in team["players"]:
                self.assertTrue(
                    any(f'"{player["name"]}" "{team["name"]}"' in query for query in queries),
                    player["name"],
                )

    def test_a_37_player_squad_searches_all_player_batches_on_a_domain(self):
        research = _squad_research(37)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            searched = []

            def searcher(query):
                searched.append(query)
                return []

            run_sequential_domain_research(
                research=research, searcher=searcher, page_fetcher=lambda *_: {},
                research_path=root / "research.json", cache_path=root / "cache.json",
                max_domains=1, budget_seconds=10_000, clock=lambda: 0,
            )
        player_queries = [q for q in searched if "T20 scorecards batting bowling career" in q]
        self.assertEqual(len(player_queries), 10)

    def test_failed_search_is_not_cached_and_is_retried_on_the_next_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_path = root / "cache.json"
            calls = {"count": 0}

            def flaky_searcher(query):
                calls["count"] += 1
                raise RuntimeError("HTTP Error 429: Too Many Requests")

            run_sequential_domain_research(
                research=_squad_research(2), searcher=flaky_searcher, page_fetcher=lambda *_: {},
                research_path=root / "r1.json", cache_path=cache_path,
                max_domains=1, budget_seconds=10_000, clock=lambda: 0,
            )
            first_run_calls = calls["count"]
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
            self.assertEqual(cache["queries"], {})

            run_sequential_domain_research(
                research=_squad_research(2), searcher=flaky_searcher, page_fetcher=lambda *_: {},
                research_path=root / "r2.json", cache_path=cache_path,
                max_domains=1, budget_seconds=10_000, clock=lambda: 0,
            )
        self.assertGreater(calls["count"], first_run_calls)

    def test_failed_page_fetch_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache_path = root / "cache.json"

            def searcher(query):
                return ["https://icc-cricket.com/match/1"]

            def failing_fetch(url, domain):
                raise RuntimeError("timed out")

            run_sequential_domain_research(
                research=_squad_research(2), searcher=searcher, page_fetcher=failing_fetch,
                research_path=root / "research.json", cache_path=cache_path,
                max_domains=1, budget_seconds=10_000, clock=lambda: 0,
            )
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        self.assertEqual(cache["pages"], {})


if __name__ == "__main__":
    unittest.main()
