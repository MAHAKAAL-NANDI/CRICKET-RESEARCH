import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "fetch_cricket_australia_histories.py"
SPEC = importlib.util.spec_from_file_location("ca_histories", MODULE_PATH)
CA = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CA)


class CricketAustraliaPlayerIdTests(unittest.TestCase):
    def test_batting_accepts_batsman_id(self):
        player, stats = CA.batting({"batsmanId": 42, "runsScored": 17, "ballsFaced": 9}, {"42": "Riley Kingsell"})
        self.assertEqual(player, "Riley Kingsell")
        self.assertEqual(stats["runs"], 17)
        self.assertEqual(stats["balls"], 9)

    def test_bowling_accepts_bowler_id(self):
        player, stats = CA.bowling({"bowlerId": 77, "wicketsTaken": 2, "runsConceded": 24}, {"77": "Bryce Jackson"})
        self.assertEqual(player, "Bryce Jackson")
        self.assertEqual(stats["wickets"], 2)
        self.assertEqual(stats["runs"], 24)

    def test_parse_maps_alternate_roster_id_to_batting_row(self):
        fixture = {
            "id": 123,
            "startDateTime": "2026-01-01T00:00:00Z",
            "homeTeamId": 1,
            "awayTeamId": 2,
            "homeTeam": {"name": "Home"},
            "awayTeam": {"name": "Away"},
        }
        card = {
            "fixture": {
                **fixture,
                "innings": [{
                    "battingTeamId": 1,
                    "bowlingTeamId": 2,
                    "batsmen": [{"batsmanId": 42, "runsScored": 17, "ballsFaced": 9}],
                }],
            },
            "players": [
                {"playerId": 42, "displayName": "Riley Kingsell", "teamId": 1},
                {"id": 77, "displayName": "Opponent", "teamId": 2},
            ],
        }
        result = CA.parse(fixture, card, {"riley kingsell": "Riley Kingsell"}, "2026-02-01")
        row = result["riley kingsell"]
        self.assertEqual(row["batting"]["runs"], 17)
        self.assertEqual(row["opponent"], "Away")

    def test_unmatched_identifier_is_not_fuzzy_matched(self):
        player, stats = CA.batting({"batsmanId": 999, "runsScored": 20}, {"42": "Riley Kingsell"})
        self.assertIsNone(player)
        self.assertIsNone(stats)




    def test_profile_id_mapping_uses_exact_roster_names_and_rejects_conflicts(self):
        wanted={"rileykingsell":"Riley Kingsell"}
        players={"rileykingsell":{"name":"Riley Kingsell"}}
        ids={}; conflicts=set()
        CA.collect_official_player_ids(
            {"players":[
                {"playerId":42,"displayName":"Riley Kingsell"},
                {"playerId":43,"displayName":"Riley Kingsell Jr"},
            ]},wanted,players,ids,conflicts,
        )
        self.assertEqual(ids,{"rileykingsell":"42"})
        self.assertEqual(conflicts,set())

        CA.collect_official_player_ids(
            {"players":[{"id":99,"displayName":"Riley Kingsell"}]},
            wanted,players,ids,conflicts,
        )
        self.assertEqual(ids,{})
        self.assertEqual(conflicts,{"rileykingsell"})
        self.assertEqual(players["rileykingsell"]["cricket_australia_player_id_status"],
                         "conflicting_scorecard_ids")

    def test_profile_api_retains_exact_response_body_for_hashing(self):
        import json
        from unittest.mock import patch

        body=json.dumps({"players":[{"id":42,"displayName":"Riley Kingsell","dob":"2001-02-03"}]})
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self): return body.encode("utf-8")
        with patch.object(CA.urllib.request,"urlopen",return_value=Response()):
            payload,url,raw=CA.get_with_body("/players",{"playerIds":"42"})
        self.assertEqual(raw,body)
        self.assertEqual(payload["players"][0]["id"],42)
        self.assertIn("playerIds=42",url)


class CricketAustraliaHistoryMergeIdentityTests(unittest.TestCase):
    def test_same_date_different_opponent_is_kept_as_separate_match(self):
        player = {
            "recent_matches": [{
                "date": "2026-01-01",
                "opponent": "Team A",
                "match_id": "ca_fixture_1",
                "source": "https://example.com/scorecard/1",
                "sources": ["https://example.com/scorecard/1"],
                "batting": {"runs": 12},
                "bowling": {"status": "did_not_bowl"},
            }]
        }
        incoming = [{
            "date": "2026-01-01",
            "opponent": "Team B",
            "match_id": "ca_fixture_2",
            "source": "https://example.com/scorecard/2",
            "batting": {"runs": 30},
            "bowling": {"wickets": 1},
        }]
        CA.merge(player, incoming)
        self.assertEqual(len(player["recent_matches"]), 2)
        by_opponent = {row["opponent"]: row for row in player["recent_matches"]}
        self.assertEqual(by_opponent["Team A"]["match_id"], "ca_fixture_1")
        self.assertEqual(by_opponent["Team A"]["batting"]["runs"], 12)
        self.assertEqual(by_opponent["Team B"]["match_id"], "ca_fixture_2")
        self.assertEqual(by_opponent["Team B"]["batting"]["runs"], 30)

    def test_same_date_same_opponent_merges_sources_without_duplicate(self):
        player = {
            "recent_matches": [{
                "date": "2026-01-01",
                "opponent": "Team A",
                "match_id": "ca_fixture_1",
                "source": "https://example.com/old",
                "sources": ["https://example.com/old"],
                "batting": {"status": "did_not_bat"},
                "bowling": {"status": "did_not_bowl"},
            }]
        }
        incoming = [{
            "date": "2026-01-01",
            "opponent": "Team A",
            "match_id": "ca_fixture_1",
            "source": "https://example.com/new",
            "batting": {"runs": 9},
            "bowling": {"wickets": 0},
        }]
        CA.merge(player, incoming)
        self.assertEqual(len(player["recent_matches"]), 1)
        row = player["recent_matches"][0]
        self.assertEqual(row["batting"]["runs"], 9)
        self.assertEqual(row["bowling"]["wickets"], 0)
        self.assertIn("https://example.com/new", row["sources"])


if __name__ == "__main__":
    unittest.main()
