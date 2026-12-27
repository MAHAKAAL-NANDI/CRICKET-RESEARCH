import unittest

from scripts.fetch_espncricinfo_statsguru_direct import finalize_history_rows


class ESPNStatsguruHistoryNormalizationTests(unittest.TestCase):
    def test_batting_only_rows_get_explicit_did_not_bowl_status(self):
        rows = [{
            "date": "2026-12-20",
            "opponent": "Opponent",
            "match_id": "espn:2026-12-20|opponent",
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
            "sources": [],
            "batting": {"runs": 24},
            "bowling": {},
        }]
        normalized, count = finalize_history_rows(rows)
        self.assertEqual(count, 1)
        self.assertEqual(normalized[0]["bowling"], {"status": "did_not_bowl"})
        self.assertEqual(normalized[0]["gender"], "male")
        self.assertEqual(normalized[0]["format"], "T20")
        self.assertIn(normalized[0]["source"], normalized[0]["sources"])

    def test_bowling_only_rows_get_explicit_did_not_bat_status(self):
        rows = [{
            "date": "2026-12-19",
            "opponent": "Opponent",
            "match_id": "espn:2026-12-19|opponent",
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
            "batting": {},
            "bowling": {"wickets": 2},
        }]
        normalized, count = finalize_history_rows(rows)
        self.assertEqual(count, 1)
        self.assertEqual(normalized[0]["batting"], {"status": "did_not_bat"})

    def test_zero_records_never_become_complete(self):
        normalized, count = finalize_history_rows([])
        self.assertEqual(normalized, [])
        self.assertEqual(count, 0)

    def test_history_is_capped_at_latest_ten_records(self):
        rows = [{
            "date": f"2026-12-{day:02d}",
            "opponent": f"Opponent {day}",
            "match_id": f"espn:{day}",
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
            "batting": {"runs": day},
            "bowling": {"status": "did_not_bowl"},
        } for day in range(1, 13)]
        normalized, count = finalize_history_rows(rows)
        self.assertEqual(len(normalized), 10)
        self.assertEqual(count, 10)
        self.assertEqual(normalized[0]["date"], "2026-12-12")


if __name__ == "__main__":
    unittest.main()
