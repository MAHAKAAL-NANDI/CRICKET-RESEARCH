import unittest

from scripts.fetch_espncricinfo_statsguru_direct import finalize_history_rows, merge_source_failures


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
        self.assertEqual(count, 0)
        self.assertEqual(normalized[0]["bowling"], {"status": "did_not_bowl"})
        self.assertEqual(normalized[0]["gender"], "male")
        self.assertEqual(normalized[0]["format"], "T20")
        self.assertIn(normalized[0]["source"], normalized[0]["sources"])

    def test_bowling_only_rows_get_explicit_did_not_bat_status(self):
        rows = [{
            "date": "2026-12-19",
            "opponent": "Opponent",
            "match_id": "espn_scorecard:987654",
            "source": "https://www.espncricinfo.com/series/example/scorecard/987654/full-scorecard",
            "batting": {},
            "bowling": {"wickets": 2},
        }]
        normalized, count = finalize_history_rows(rows)
        self.assertEqual(count, 1)
        self.assertEqual(normalized[0]["batting"], {"status": "did_not_bat"})

    def test_final_normalizer_downgrades_stale_complete_status_for_six_records(self):
        from scripts.enforce_t20_histories import normalize_histories
        from scripts.validate_research_ready import validate_player_history_coverage

        key = "India|Sri Lanka|2026-12-27"
        player = {
            "name": "Example Player",
            "history_required_records": 10,
            "history_verified_records": 6,
            "history_status": "complete_last_10",
            "recent_matches": [{
                "date": f"2026-12-{day:02d}",
                "opponent": f"Opponent {day}",
                "format": "T20",
                "gender": "male",
                "match_id": f"m{day}",
                "source": f"https://cricsheet.org/matches/m{day}",
                "batting": {"runs": day},
                "bowling": {"status": "did_not_bowl"},
            } for day in range(1, 7)],
        }
        data = {
            "target_match": {
                "team_1": "India", "team_2": "Sri Lanka",
                "date": "2026-12-27", "format": "T20I",
            },
            "cricsheet_history_target_key": key,
            "cricsheet_history_checked_at": "2026-12-27T12:00:00+00:00",
            "teams": [{"name": "India", "players": [player]}],
        }
        normalize_histories(data, mark=True, checked="2026-12-27T12:00:00+00:00")
        self.assertEqual(player["history_status"], "partial_verified_history")
        self.assertEqual(player["history_verified_records"], 6)
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("partial histories block report readiness", reason)

    def test_zero_records_never_become_complete(self):
        normalized, count = finalize_history_rows([])
        self.assertEqual(normalized, [])
        self.assertEqual(count, 0)

    def test_rows_on_or_after_fixture_date_are_excluded(self):
        rows = [{
            "date": day,
            "opponent": "Opponent",
            "match_id": "espn:" + day,
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
            "batting": {"runs": 10},
            "bowling": {"status": "did_not_bowl"},
        } for day in ("2026-12-25", "2026-12-27", "2026-12-28")]
        normalized, count = finalize_history_rows(rows, before_date="2026-12-27")
        self.assertEqual(count, 0)
        self.assertEqual([row["date"] for row in normalized], ["2026-12-25"])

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
        self.assertEqual(count, 0)
        self.assertEqual(normalized[0]["date"], "2026-12-12")


    def test_verified_local_registry_resolves_anlezark_without_google(self):
        from unittest.mock import patch
        from scripts.fetch_espncricinfo_statsguru_direct import resolve_player_id

        with patch("scripts.fetch_espncricinfo_statsguru_direct.load_player_meta_rows", return_value=[]):
            self.assertEqual(resolve_player_id("Austin Anlezark"), "1357425")
            self.assertEqual(resolve_player_id("Liam Blackford"), "1295849")

    def test_statsguru_failure_merge_preserves_other_espn_collector_failures(self):
        existing = {
            "Mitch Perry": "ESPN profile collector: HTTP 403",
            "Hamish McKenzie": "Google profile resolution unavailable",
        }
        previous_statsguru = {"Hamish McKenzie": "old Statsguru failure"}
        current_statsguru = {"Tom Straker": "Statsguru batting table missing"}
        merged = merge_source_failures(existing, previous_statsguru, current_statsguru)
        self.assertEqual(merged["Mitch Perry"], "ESPN profile collector: HTTP 403")
        self.assertNotIn("Hamish McKenzie", merged)
        self.assertEqual(merged["Tom Straker"], "Statsguru batting table missing")

if __name__ == "__main__":
    unittest.main()
