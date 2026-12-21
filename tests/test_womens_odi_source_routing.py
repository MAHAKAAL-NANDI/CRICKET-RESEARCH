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
TEST_SQUADS = {
    "West Indies Women": [
        "Hayley Matthews", "Chinelle Henry", "Aaliyah Alleyne", "Eboni Brathwaite",
        "Shemaine Campbelle", "Jahzara Claxton", "Deandra Dottin", "Afy Fletcher",
        "Jannillea Glasgow", "Realeanna Grimmond", "Shawnisha Hector", "Zaida James",
        "Mandy Mangru", "Karishma Ramharack", "Stafanie Taylor",
    ],
    "Pakistan Women": [
        "Fatima Sana", "Ayesha Zafar", "Gull Feroza", "Momina Riasat", "Muneeba Ali",
        "Najiha Alvi", "Nashra Sundhu", "Sadaf Shamas", "Shawaal Zulfiqar", "Sidra Amin",
        "Syeda Aroob Shah", "Tasmia Rubab", "Tuba Hassan", "Umm-e-Hani", "Waheeda Akhtar",
    ],
}

def run_squad_loader(data, research_path):
    target = data["target_match"]
    fixture = {
        "target_match": target,
        "squad_source": "https://www.cricbuzz.com/live-cricket-scorecard/179465",
        "squads": TEST_SQUADS,
    }
    fixture_path = research_path.parent / "fixture.json"
    fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
    old_data, old_fixture = squads.DATA, squads.FIXTURE
    squads.DATA, squads.FIXTURE = research_path, fixture_path
    try:
        squads.main()
    finally:
        squads.DATA, squads.FIXTURE = old_data, old_fixture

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

    def test_tigzig_player_query_uses_bounded_two_query_pattern(self):
        match_columns = ["match_id", "date", "team1", "team2", "venue", "event", "winner", "outcome"]
        ball_columns = [
            "match_id", "striker", "bowler", "runs_off_bat", "extras", "wides",
            "noballs", "byes", "legbyes", "wicket_type", "other_wicket_type",
            "player_out", "non_boundary", "innings", "over_no", "delivery_in_over",
        ]
        calls = []
        def fake_query(sql):
            calls.append(sql)
            if len(calls) == 1:
                return {"columns": match_columns, "rows": [[123, "2026-01-01", "West Indies", "Pakistan", "Windsor Park", "ODI", "West Indies", None]]}
            return {"columns": ball_columns, "rows": [[123, "H Matthews", "Player Example", 30, 0, 0, 0, 0, 0, None, None, None, False, 1, 1, 1]]}
        with patch.object(tigzig, "query", side_effect=fake_query):
            rows = tigzig.player_query("H Matthews", [], [], "2026-12-20")
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(len(sql) < 3500 for sql in calls))
        self.assertIn("SELECT DISTINCT", calls[0])
        self.assertIn("LIMIT 10", calls[0])
        self.assertIn("match_id IN (123)", calls[1])
        self.assertNotIn("SUM(", calls[1])
        self.assertEqual(rows[0]["bat_runs"], 30)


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
            run_squad_loader(data, path)
            updated = json.loads(path.read_text(encoding="utf-8"))
        hayley = next(p for p in updated["teams"][0]["players"] if p["name"] == "Hayley Matthews")
        self.assertEqual(hayley["recent_matches"], [{"match_id": "old-1"}])
        self.assertEqual(hayley["cricsheet_canonical_name"], "H Matthews")

    def test_confirmed_xi_replaces_full_squad_on_subsequent_refresh(self):
        key = "West Indies Women|Pakistan Women|2026-12-20"
        xi = {team: players[:11] for team, players in TEST_SQUADS.items()}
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

    def test_naive_timestamp_cannot_replace_published_squads(self):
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
                "source": "https://www.windiescricket.com/match/179465",
                "announced_at": "2026-12-20T17:00:00", "teams": xi,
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
        self.assertEqual([len(team["players"]) for team in updated["teams"]], [15, 15])
        self.assertEqual(updated["official_playing_xi"]["status"], "unconfirmed")

    def test_cricbuzz_candidate_cannot_replace_published_squads(self):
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
                "source": "https://www.cricbuzz.com/cricket-match-facts/179465/",
                "announced_at": "2026-12-20T17:00:00Z", "teams": xi,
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
        self.assertEqual([len(team["players"]) for team in updated["teams"]], [15, 15])
        self.assertEqual(updated["official_playing_xi"]["status"], "unconfirmed")
        self.assertEqual(updated["official_playing_xi_candidate"]["status"], "candidate_unverified")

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

    def test_four_manual_scorecard_aliases_resolve_remaining_squad_players(self):
        expected = {
            "Shemaine Campbelle": ("S Campbelle", "SA Campbelle"),
            "Afy Fletcher": ("A Fletcher", "ASS Fletcher"),
            "Nashra Sundhu": ("Nashra Sandhu", "N Sandhu", "N Sundhu"),
            "Sidra Amin": ("Sidra Ameen", "S Amin", "S Ameen"),
        }
        for full_name, aliases in expected.items():
            with self.subTest(player=full_name):
                wanted, players, resolved = collector.build_wanted_players(
                    [{"name": full_name}], [], []
                )
                self.assertTrue(all(collector.norm(alias) in wanted for alias in aliases))
                self.assertEqual(players[collector.norm(aliases[0])]["name"], full_name)
                self.assertEqual(resolved, 1)

    def test_unique_surname_and_initial_resolve_abbreviated_cricsheet_name(self):
        wanted, players, resolved = collector.build_wanted_players(
            [{"name": "Deandra Dottin"}],
            [{"identifier": "dottin-1", "name": "DJS Dottin", "unique_name": "DJS Dottin"}],
            [],
        )
        self.assertEqual(wanted, {"djs dottin": "Deandra Dottin"})
        self.assertEqual(players["djs dottin"]["cricsheet_canonical_name"], "DJS Dottin")
        self.assertEqual(resolved, 1)

    def test_ambiguous_surname_does_not_guess_player_identity(self):
        wanted, players, resolved = collector.build_wanted_players(
            [{"name": "Chinelle Henry"}],
            [
                {"identifier": "henry-1", "name": "C Henry", "unique_name": "C Henry"},
                {"identifier": "henry-2", "name": "C Henry (2)", "unique_name": "C Henry (2)"},
            ],
            [],
        )
        self.assertEqual(resolved, 0)
        self.assertEqual(wanted, {"chinelle henry": "Chinelle Henry"})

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
