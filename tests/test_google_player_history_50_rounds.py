import unittest
from urllib.parse import parse_qs, urlsplit

from scripts.fetch_google_player_histories import collect_player_history


PROFILE = '<a href="https://www.espncricinfo.com/cricketers/example-player-12345">Example Player</a>'
IDENTITY = '<html><head><title>Example Player Profile - ESPNcricinfo</title></head></html>'


def history_page(page):
    start = (page - 1) * 5
    rows = []
    for index in range(start + 1, start + 6):
        rows.append(
            '<tr>'
            f'<td><a href="https://www.espncricinfo.com/series/example/scorecard/{10000 + index}/full-scorecard">Team A vs Team B</a></td>'
            f'<td>{20 + index}</td><td>1/20</td>'
            f'<td>{index:02d}-Dec-2026</td><td>Ground</td><td>T20</td>'
            '</tr>'
        )
    return (
        '<table><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>'
        + ''.join(rows) + '</table>'
    )


class GooglePlayerHistoryRoundsTests(unittest.TestCase):
    def test_searches_each_player_until_ten_verified_unique_scorecards(self):
        searches = []
        pages = []

        def searcher(url):
            searches.append(url)
            return PROFILE

        def fetcher(url):
            if url.endswith("/matches?page=1"):
                pages.append(1)
                return history_page(1)
            if url.endswith("/matches?page=2"):
                pages.append(2)
                return history_page(2)
            return IDENTITY

        player = {"name": "Example Player", "recent_matches": []}
        result = collect_player_history(
            player, "2026-12-29", searcher=searcher, fetcher=fetcher
        )
        self.assertTrue(result["complete"])
        self.assertEqual(result["verified_unique_records"], 10)
        self.assertEqual(result["rounds_used"], 2)
        self.assertEqual(len(searches), 2)
        self.assertEqual(pages, [1, 2])
        self.assertEqual(player["history_status"], "complete_last_10")
        self.assertEqual(len(player["recent_matches"]), 10)

    def test_exhausts_fifty_google_rounds_and_keeps_missing_history_incomplete(self):
        searches = []

        def searcher(url):
            searches.append(url)
            return "<html>No verified profile result</html>"

        player = {"name": "Unresolved Player", "recent_matches": []}
        result = collect_player_history(
            player, "2026-12-29", searcher=searcher, fetcher=lambda _url: IDENTITY
        )
        self.assertFalse(result["complete"])
        self.assertEqual(result["rounds_used"], 50)
        self.assertEqual(result["round_limit"], 50)
        self.assertEqual(result["verified_unique_records"], 0)
        self.assertEqual(len(searches), 50)
        self.assertEqual(player["history_status"], "no_verified_records_in_checked_sources")

    def test_non_t20_existing_rows_do_not_count_toward_ten(self):
        existing = [
            {
                "date": f"2026-12-{index:02d}",
                "opponent": f"Opponent {index}",
                "format": "ODI",
                "gender": "male",
                "match_id": f"odi-{index}",
                "source": f"https://www.espncricinfo.com/series/example/scorecard/{20000 + index}/full-scorecard",
                "batting": {"runs": 20},
                "bowling": {"wickets": 1, "runs": 20},
            }
            for index in range(1, 11)
        ]
        searches = []

        def searcher(url):
            searches.append(url)
            return "<html>No verified profile result</html>"

        player = {"name": "Example Player", "recent_matches": existing}
        result = collect_player_history(
            player, "2026-12-29", searcher=searcher, fetcher=lambda _url: IDENTITY
        )
        self.assertFalse(result["complete"])
        self.assertEqual(result["verified_unique_records"], 0)
        self.assertEqual(player["history_verified_records"], 0)
        self.assertEqual(player["recent_matches"], [])
        self.assertEqual(len(searches), 50)

    def test_google_rounds_use_distinct_query_pages(self):
        urls = []

        def searcher(url):
            urls.append(url)
            return "<html>No profile</html>"

        collect_player_history(
            {"name": "Example Player", "recent_matches": []},
            "2026-12-29", searcher=searcher, fetcher=lambda _url: IDENTITY,
            max_rounds=12,
        )
        queries = [parse_qs(urlsplit(url).query)["q"][0] for url in urls]
        starts = [parse_qs(urlsplit(url).query)["start"][0] for url in urls]
        self.assertEqual(len(set(queries[:10])), 10)
        self.assertEqual(starts[0], "0")
        self.assertEqual(starts[10], "10")


if __name__ == "__main__":
    unittest.main()
