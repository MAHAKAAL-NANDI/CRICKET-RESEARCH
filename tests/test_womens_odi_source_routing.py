import importlib.util
import unittest
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "fetch_cricsheet_histories", ROOT / "scripts" / "fetch_cricsheet_histories.py"
)
collector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collector)
SQUADS_SPEC = importlib.util.spec_from_file_location(
    "fetch_match_squads", ROOT / "scripts" / "fetch_match_squads.py"
)
squads = importlib.util.module_from_spec(SQUADS_SPEC)
SQUADS_SPEC.loader.exec_module(squads)
TIGZIG_SPEC = importlib.util.spec_from_file_location(
    "fetch_tigzig_odi_histories", ROOT / "scripts" / "fetch_tigzig_odi_histories.py"
)
tigzig = importlib.util.module_from_spec(TIGZIG_SPEC)
TIGZIG_SPEC.loader.exec_module(tigzig)


class WomensOdiSourceRoutingTests(unittest.TestCase):
    def setUp(self):
        collector.TARGET_FORMAT = "WODI"
        collector.TARGET_GENDER = "female"
        collector.ARCHIVES = [
            ("Cricsheet Women ODI archive", "odis_female_json.zip"),
            ("All Cricsheet matches (target format filtered)", "all_json.zip"),
        ]

    def test_tigzig_normalizes_womens_team_names(self):
        self.assertEqual(tigzig.norm("West Indies Women"), "west indies")
        self.assertEqual(tigzig.norm("Pakistan Women"), "pakistan")

    def test_tigzig_player_query_uses_portable_boolean_expression(self):
        ball_columns = [
            "match_id", "striker", "bowler", "runs_off_bat", "extras", "wides",
            "noballs", "byes", "legbyes", "wicket_type", "non_boundary",
        ]
        match_columns = [
            "match_id", "start_date", "team1", "team2", "venue", "event",
            "winner", "match_type", "gender",
        ]
        captured = []
        with patch.object(tigzig, "query", side_effect=lambda sql: captured.append(sql) or {"columns": [], "rows": []}):
            tigzig.player_query("Hayley Matthews", ball_columns, match_columns, "2026-12-20")
        self.assertEqual(len(captured), 1)
        self.assertLess(len(captured[0]), 3500)
        self.assertIn("CAST(b.\"non_boundary\" AS VARCHAR)", captured[0])
        self.assertNotIn("GREATEST(", captured[0])

    def test_tigzig_postgres_rejection_retries_same_sql_on_duckdb(self):
        rejected = HTTPError(
            tigzig.API, 400, "Rejected", {},
            io.BytesIO(b'{"error":{"code":"REJECTED"},"hint":"Try the same query on DuckDB: /v1/query/duckdb"}')
        )

        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return b'{"format":"json","columns":["ok"],"rows":[[1]],"truncated":false}'

        with patch.object(tigzig.urllib.request, "urlopen", side_effect=[rejected, Response()]) as request:
            result = tigzig.query("SELECT 1")
        self.assertEqual(result["rows"], [[1]])
        self.assertEqual(request.call_count, 2)
        self.assertIn("/v1/query/duckdb", request.call_args.args[0].full_url)

    def test_squad_refresh_preserves_histories_for_same_fixture(self):
        key = "West Indies Women|Pakistan Women|2026-12-20"
        data = {
            "target_match": {
                "team_1": "West Indies Women", "team_2": "Pakistan Women",
                "date": "2026-12-20", "format": "ODI",
            },
            "squad_source": {"fixture_key": key},
            "teams": [{
                "name": "West Indies Women",
                "players": [{
                    "name": "Hayley Matthews", "recent_matches": [{"match_id": "old-1"}],
                    "history_required_records": 10, "cricsheet_canonical_name": "H Matthews",
                }],
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "research.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            original = squads.DATA
            squads.DATA = path
            try:
                squads.main()
                updated = json.loads(path.read_text(encoding="utf-8"))
            finally:
                squads.DATA = original
        hayley = next(p for p in updated["teams"][0]["players"] if p["name"] == "Hayley Matthews")
        self.assertEqual(hayley["recent_matches"], [{"match_id": "old-1"}])
        self.assertEqual(hayley["cricsheet_canonical_name"], "H Matthews")

    def test_confirmed_xi_replaces_full_squad_on_subsequent_refresh(self):
        key = "West Indies Women|Pakistan Women|2026-12-20"
        xi = {team: players[:11] for team, players in squads.SQUADS.items()}
        data = {
            "target_match": {
                "team_1": "West Indies Women", "team_2": "Pakistan Women",
                "date": "2026-12-20", "format": "ODI",
            },
            "squad_source": {"fixture_key": key},
            "official_playing_xi": {
                "status": "confirmed", "target_match_key": key,
                "source": "https://www.windiescricket.com/official-match-centre",
                "announced_at": "2026-12-20T17:00:00Z",
                "teams": xi,
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "research.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            original = squads.DATA
            squads.DATA = path
            try:
                squads.main()
                updated = json.loads(path.read_text(encoding="utf-8"))
            finally:
                squads.DATA = original
        self.assertEqual([len(team["players"]) for team in updated["teams"]], [11, 11])
        self.assertEqual(updated["squad_source"]["status"], "official_playing_xi")
        self.assertEqual(updated["teams"][0]["players"][0]["name"], xi["West Indies Women"][0])

    def test_squad_refresh_clears_histories_for_a_different_fixture(self):
        data = {
            "target_match": {
                "team_1": "West Indies Women", "team_2": "Pakistan Women",
                "date": "2026-12-20", "format": "ODI",
            },
            "squad_source": {"fixture_key": "previous-fixture"},
            "teams": [{"name": "West Indies Women", "players": [{
                "name": "Hayley Matthews", "recent_matches": [{"match_id": "old-1"}],
            }]}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "research.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            original = squads.DATA
            squads.DATA = path
            try:
                squads.main()
                updated = json.loads(path.read_text(encoding="utf-8"))
            finally:
                squads.DATA = original
        hayley = next(p for p in updated["teams"][0]["players"] if p["name"] == "Hayley Matthews")
        self.assertEqual(hayley["recent_matches"], [])

    def test_full_squad_names_resolve_to_cricsheet_canonical_names(self):
        wanted, players, resolved = collector.build_wanted_players(
            [{"name": "Hayley Matthews"}],
            [{"identifier": "abc123", "name": "H Matthews", "unique_name": "H Matthews"}],
            [{"identifier": "abc123", "name": "Hayley Matthews"}],
        )
        self.assertEqual(wanted, {"h matthews": "Hayley Matthews"})
        self.assertIn("h matthews", players)
        self.assertEqual(players["h matthews"]["cricsheet_canonical_name"], "H Matthews")
        self.assertEqual(resolved, 1)

    def test_only_womens_odi_records_pass_format_filter(self):
        self.assertTrue(collector.is_target_format({"match_type": "ODI", "gender": "female"}))
        self.assertFalse(collector.is_target_format({"match_type": "T20I", "gender": "female"}))
        self.assertFalse(collector.is_target_format({"match_type": "ODI", "gender": "male"}))
        self.assertFalse(collector.is_target_gender({"match_type": "ODI"}))

    def test_h2h_matches_normalize_women_suffix_on_team_names(self):
        payload = {
            "info": {
                "dates": ["2026-01-01"], "match_type": "ODI", "gender": "female",
                "teams": ["West Indies", "Pakistan"],
                "outcome": {"winner": "West Indies", "by": {"runs": 10}},
                "venue": "Windsor Park",
            },
            "innings": [
                {"team": "West Indies", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 20}}]}]},
                {"team": "Pakistan", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 10}}]}]},
            ],
        }
        row = collector.parse_h2h_match(
            payload, "h2h.json", "Cricsheet Women ODI archive",
            "2026-02-01", ["West Indies Women", "Pakistan Women"]
        )
        self.assertIsNotNone(row)
        self.assertIn("West Indies vs Pakistan", row["teams"])

    def test_venue_history_includes_other_formats_and_genders(self):
        payload = {
            "info": {
                "dates": ["2026-01-01"], "match_type": "T20", "gender": "male",
                "teams": ["West Indies", "Pakistan"],
                "outcome": {"winner": "West Indies", "by": {"runs": 10}},
                "venue": "Windsor Park",
            },
            "innings": [
                {"team": "West Indies", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 20}}]}]},
                {"team": "Pakistan", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 10}}]}]},
            ],
        }
        row = collector.parse_ground_match(
            payload, "venue.json", "All Cricsheet matches (target format filtered)",
            "2026-02-01", "Windsor Park"
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["format"], "T20")

    def test_player_history_includes_other_womens_formats(self):
        payload = {
            "info": {
                "dates": ["2026-01-01"], "match_type": "T20", "gender": "female",
                "teams": ["West Indies", "Pakistan"],
                "players": {"West Indies": ["H Matthews"], "Pakistan": ["Player Example"]},
                "event": {"name": "Women's T20I"}, "venue": "Windsor Park",
            },
            "innings": [
                {"team": "West Indies", "overs": [{"over": 0, "deliveries": [{"batter": "H Matthews", "bowler": "Player Example", "runs": {"batter": 1, "total": 1}}]}]},
            ],
        }
        rows = collector.parse_cricsheet_match(
            payload, "t20.json", "All Cricsheet matches (target format filtered)",
            "2026-02-01", {"h matthews": "Hayley Matthews"}
        )
        self.assertEqual(rows["h matthews"]["format"], "T20I")
        self.assertEqual(rows["h matthews"]["gender"], "female")

    def test_player_history_is_labelled_as_odi_and_uses_womens_archive(self):
        payload = {
            "info": {
                "dates": ["2026-01-01"],
                "match_type": "ODI",
                "gender": "female",
                "teams": ["West Indies", "Pakistan"],
                "players": {
                    "West Indies": ["Hayley Matthews"],
                    "Pakistan": ["Player Example"],
                },
                "event": {"name": "Women's ODI"},
                "venue": "Windsor Park",
            },
            "innings": [
                {
                    "team": "West Indies",
                    "overs": [
                        {
                            "over": 0,
                            "deliveries": [
                                {
                                    "batter": "Hayley Matthews",
                                    "bowler": "Player Example",
                                    "runs": {"batter": 1, "total": 1},
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        records = collector.parse_cricsheet_match(
            payload, "example.json", "Cricsheet Women ODI archive",
            "2026-02-01", {"hayley matthews": "Hayley Matthews"}
        )
        row = records["hayley matthews"]
        self.assertEqual(row["format"], "ODI")
        self.assertIn("odis_female_json.zip", row["source"])
        self.assertEqual(row["opponent"], "Pakistan")


if __name__ == "__main__":
    unittest.main()
