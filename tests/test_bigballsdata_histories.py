import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "fetch_bigballsdata_histories",
    Path(__file__).resolve().parents[1] / "scripts" / "fetch_bigballsdata_histories.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class BigBallsDataHistoryTests(unittest.TestCase):
    def setUp(self):
        self.player = {"name": "Josh Philippe", "history_required_records": 10}
        self.players = {MODULE.norm(self.player["name"]): self.player}
        self.match = {
            "id": "match-123",
            "kickoff_utc": "2026-01-10T00:00:00.000Z",
            "status": "finished",
            "league": "Big Bash League",
            "home": {"name": "Sydney Sixers"},
            "away": {"name": "Melbourne Renegades"},
            "venue": "Sydney Cricket Ground",
        }

    def test_resolves_multi_initial_scorecard_name_when_squad_match_is_unique(self):
        player = {"name": "Nathan Ellis"}
        players = MODULE.build_players_by_name([player])
        self.assertIs(MODULE.resolve_player_name("N.T. Ellis", players), player)

    def test_rejects_ambiguous_multi_initial_scorecard_name(self):
        first = {"name": "Nathan Ellis"}
        second = {"name": "Nicholas Ellis"}
        players = MODULE.build_players_by_name([first, second])
        self.assertIsNone(MODULE.resolve_player_name("N.T. Ellis", players))

    def test_reads_documented_kickoff_utc_date(self):
        self.assertEqual(MODULE.match_date(self.match), "2026-01-10")

    def test_kickoff_utc_drives_scorecard_record_date(self):
        payload = {
            "data": {"innings": [{
                "team": "Sydney Sixers",
                "batting": [{
                    "player_name": "Josh Philippe", "runs": 42, "balls": 27,
                    "fours": 5, "sixes": 1, "strike_rate": "155.56",
                }],
                "bowling": [],
            }]},
            "meta": {"available": True},
        }
        records, status = MODULE.build_match_records(
            self.match, payload, self.players, "2026-01-11", "Big Bash League"
        )
        self.assertEqual(status, "ok")
        self.assertEqual(records[id(self.player)]["date"], "2026-01-10")

    def test_maps_bbl_competition(self):
        self.assertEqual(MODULE.competition_series("KFC BBL|16, Match 9"), "Big Bash League")

    def test_maps_other_mens_t20_competitions(self):
        self.assertEqual(MODULE.competition_series("Vitality Blast 2026"), "Vitality Blast")
        self.assertEqual(MODULE.competition_series("T20 Max"), "T20 Max")
        self.assertEqual(MODULE.competition_series("Top End T20 Series"), "Top End T20")

    def test_accepts_exact_top_end_global_super_league_and_mackay_series_labels(self):
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Top End T20 Series 2025"}, "Top End T20 Series"
        ))
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Top End T20 Series 2024"}, "Top End T20 Series 2024"
        ))
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Global Super League 2026"}, "Global Super League 2026"
        ))
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Mackay T20 Championship 2025"}, "Mackay T20 Championship 2025"
        ))
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Global Super League 2026"}, "Global Super League"
        ))
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Mackay T20 Championship 2025"}, "Mackay T20 Championship"
        ))

    def test_fetch_series_matches_uses_offset_pagination(self):
        calls = []
        original = MODULE.request_json

        def fake_request(path, api_key):
            query = MODULE.urllib.parse.parse_qs(path.split("?", 1)[1])
            offset = int(query["offset"][0])
            limit = int(query["limit"][0])
            calls.append((offset, limit, query["series"][0]))
            pages = {
                0: [{"id": "m1"}, {"id": "m2"}],
                2: [{"id": "m3"}],
            }
            return {"data": {"matches": pages.get(offset, [])}}

        MODULE.request_json = fake_request
        try:
            rows = MODULE.fetch_series_matches(
                "test-key", "Top End T20 Series", max_rows=5, page_size=2
            )
        finally:
            MODULE.request_json = original

        self.assertEqual([row["id"] for row in rows], ["m1", "m2", "m3"])
        self.assertEqual(calls, [
            (0, 2, "Top End T20 Series"),
            (2, 2, "Top End T20 Series"),
        ])

    def test_filters_big_bash_and_vitality_blast_series_independently(self):
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Vitality Blast Men 2025"}, "Vitality Blast"
        ))
        self.assertFalse(MODULE.belongs_to_series(
            {"league": "Big Bash League"}, "Vitality Blast"
        ))
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "KFC Big Bash League 2026-27"}, "Big Bash League"
        ))

    def test_rejects_unlabeled_match_even_when_series_query_was_used(self):
        self.assertFalse(MODULE.belongs_to_series({}, "Big Bash League"))
        self.assertFalse(MODULE.belongs_to_series(
            {"league": "India Women in South Africa 2026/27"}, "Big Bash League"
        ))

    def test_unknown_target_competition_is_not_treated_as_a_series(self):
        self.assertEqual(MODULE.competition_series("India Women in South Africa 2026/27"), "")

    def test_rejects_abandoned_no_result_and_dls_matches(self):
        for status in ("abandoned", "no result", "DLS revised target"):
            self.assertFalse(MODULE.is_finished({"status": status}))
        self.assertTrue(MODULE.is_finished({"status": "finished"}))

    def test_maps_wbbl_separately_from_mens_bbl(self):
        self.assertEqual(MODULE.competition_series("WBBL|12"), "Women's Big Bash League")
        self.assertEqual(MODULE.competition_series("KFC BBL|16"), "Big Bash League")

    def test_failed_attempt_uses_short_retry_cooldown(self):
        now = MODULE.datetime(2026, 12, 21, 12, 0, tzinfo=MODULE.timezone.utc)
        attempted = {
            "bigballsdata_player_history_target_key": "Sydney Sixers|Melbourne Renegades|2026-12-22",
            "bigballsdata_player_history_attempted_at": "2026-12-21T11:50:00+00:00",
        }
        self.assertTrue(MODULE.cooldown_active(
            attempted, "Sydney Sixers|Melbourne Renegades|2026-12-22", now=now
        ))

    def test_extracts_batting_and_bowling_for_exact_player(self):
        payload = {
            "data": {
                "innings": [
                    {
                        "team": "Sydney Sixers",
                        "batting": [{
                            "player_name": "Josh Philippe", "runs": 42, "balls": 27,
                            "fours": 5, "sixes": 1, "strike_rate": "155.56",
                            "dismissal": "caught",
                        }],
                        "bowling": [],
                    },
                    {
                        "team": "Melbourne Renegades",
                        "batting": [{"player_name": "Other Player", "runs": 10, "balls": 9}],
                        "bowling": [{
                            "player_name": "Josh Philippe", "overs": "1.0", "maidens": 0,
                            "runs": 8, "wickets": 0, "economy": "8.00",
                        }],
                    },
                ]
            },
            "meta": {"available": True},
        }
        records, status = MODULE.build_match_records(
            self.match, payload, self.players, "2026-01-11", "Big Bash League"
        )
        self.assertEqual(status, "ok")
        record = records[id(self.player)]
        self.assertEqual(record["opponent"], "Melbourne Renegades")
        self.assertEqual(record["batting"]["runs"], 42)
        self.assertEqual(record["bowling"]["wickets"], 0)
        self.assertEqual(record["source_name"], MODULE.SOURCE_NAME)

    def test_unavailable_scorecard_is_not_zero_stats(self):
        records, status = MODULE.build_match_records(
            self.match, {"data": {}, "meta": {"available": False}},
            self.players, "2026-01-11", "Big Bash League"
        )
        self.assertEqual(records, {})
        self.assertEqual(status, "unavailable")

    def test_does_not_mix_womens_and_mens_big_bash_records(self):
        self.assertFalse(MODULE.belongs_to_series(
            {"league": "Women's Big Bash League"}, "Big Bash League"
        ))
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Big Bash League"}, "Big Bash League"
        ))
        self.assertTrue(MODULE.belongs_to_series(
            {"league": "Women's Big Bash League"}, "Women's Big Bash League"
        ))

    def test_rejects_unfinished_or_target_day_match(self):
        unfinished = dict(self.match, status="live")
        records, status = MODULE.build_match_records(
            unfinished, {"data": {"innings": []}}, self.players,
            "2026-01-11", "Big Bash League"
        )
        self.assertEqual(records, {})
        self.assertEqual(status, "not_completed_or_outside_window")

        records, status = MODULE.build_match_records(
            self.match, {"data": {"innings": []}}, self.players,
            "2026-01-10", "Big Bash League"
        )
        self.assertEqual(records, {})
        self.assertEqual(status, "not_completed_or_outside_window")

    def test_collection_cooldown_prevents_repeated_quota_spend(self):
        now = MODULE.datetime(2026, 12, 21, 12, 0, tzinfo=MODULE.timezone.utc)
        recent_success = {
            "bigballsdata_player_history_target_key": "Sydney Sixers|Melbourne Renegades|2026-12-22",
            "bigballsdata_player_history_checked_at": "2026-12-21T08:00:00+00:00",
        }
        self.assertTrue(MODULE.cooldown_active(
            recent_success, "Sydney Sixers|Melbourne Renegades|2026-12-22", now=now
        ))
        self.assertFalse(MODULE.cooldown_active(
            recent_success, "Sydney Sixers|Melbourne Renegades|2026-12-22", now=now, force=True
        ))
        self.assertFalse(MODULE.cooldown_active(
            recent_success, "Other Fixture|Opponent|2026-12-22", now=now
        ))

    def test_merge_keeps_existing_stats_and_adds_source(self):
        old = [{
            "date": "2026-01-10", "opponent": "Melbourne Renegades",
            "batting": {"runs": 40, "balls": 25},
            "bowling": {"status": "did_not_bowl"},
            "sources": ["https://official.example/scorecard"],
        }]
        incoming = [{
            "date": "2026-01-10", "opponent": "Melbourne Renegades",
            "batting": {"runs": 99, "balls": 30},
            "bowling": {"overs": "1.0", "runs": 8, "wickets": 0},
            "source": "https://api.bigballsdata.com/v1/cricket/matches/match-123/scorecard",
            "sources": ["https://api.bigballsdata.com/v1/cricket/matches/match-123/scorecard"],
        }]
        merged = MODULE.merge_history(old, incoming, 10)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["batting"]["runs"], 40)
        self.assertEqual(merged[0]["bowling"]["wickets"], 0)
        self.assertEqual(len(merged[0]["sources"]), 2)



    def test_first_429_opens_run_wide_breaker_and_records_retry_after(self):
        calls = []
        original = MODULE.urllib.request.urlopen

        def limited(request, timeout=0):
            calls.append(request.full_url)
            raise MODULE.urllib.error.HTTPError(
                request.full_url, 429, "Too Many Requests",
                {"Retry-After": "90"}, None,
            )

        MODULE.RATE_LIMIT_STATE.update({"active": False, "retry_after": ""})
        MODULE.urllib.request.urlopen = limited
        observed_state = {}
        try:
            with self.assertRaises(MODULE.ProviderRateLimitError):
                MODULE.request_json("/v1/cricket/matches", "test-key")
            observed_state = dict(MODULE.RATE_LIMIT_STATE)
            with self.assertRaises(MODULE.ProviderRateLimitError):
                MODULE.request_json("/v1/cricket/matches/second", "test-key")
        finally:
            MODULE.urllib.request.urlopen = original
            MODULE.RATE_LIMIT_STATE.update({"active": False, "retry_after": ""})

        self.assertEqual(len(calls), 1)
        self.assertTrue(observed_state["active"])
        self.assertEqual(observed_state["retry_after"], "90")
        self.assertTrue(calls[0].split("?")[0].endswith("/v1/cricket/matches"))


if __name__ == "__main__":
    unittest.main()
