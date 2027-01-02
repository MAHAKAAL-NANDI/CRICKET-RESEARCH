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
            "gameType": "T20 Domestic",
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

    def test_parser_preserves_official_one_day_format(self):
        fixture = {
            "id": 124, "startDateTime": "2026-01-02T00:00:00Z",
            "gameType": "List A", "homeTeamId": 1, "awayTeamId": 2,
            "homeTeam": {"name": "Home"}, "awayTeam": {"name": "Away"},
        }
        card = {"fixture": {**fixture, "innings": []}, "players": []}
        self.assertEqual(CA.canonical_match_format("One Day"), "")
        self.assertEqual(CA.canonical_match_format("One-Day Cup"), "LIST A")
        self.assertEqual(CA.canonical_match_format("List A"), "LIST A")
        self.assertEqual(CA.canonical_match_format("First Class"), "FC")
        self.assertEqual(CA.canonical_match_format("Sheffield Shield"), "FC")
        self.assertEqual(CA.canonical_match_format("One Day International"), "ODI")
        self.assertEqual(CA.canonical_match_format("T20 Domestic"), "T20")
        self.assertEqual(CA.canonical_match_format("Twenty20 International"), "T20I")
        self.assertEqual(CA.canonical_match_format("IT20"), "IT20")

    def test_parse_does_not_default_missing_format_to_t20(self):
        fixture = {
            "id": 125, "startDateTime": "2026-01-02T00:00:00Z",
            "homeTeamId": 1, "awayTeamId": 2,
            "homeTeam": {"name": "Home"}, "awayTeam": {"name": "Away"},
        }
        card = {"fixture": {**fixture, "innings": [{
            "battingTeamId": 1, "bowlingTeamId": 2,
            "batsmen": [{"batsmanId": 42, "runsScored": 17}],
        }]}, "players": [{"playerId": 42, "displayName": "Riley Kingsell", "teamId": 1}]}
        self.assertEqual(CA.parse(fixture, card, {"riley kingsell": "Riley Kingsell"}, "2026-02-01"), {})

    def test_parse_uses_scorecard_format_when_fixture_list_omits_it(self):
        fixture = {
            "id": 126, "startDateTime": "2026-01-02T00:00:00Z",
            "homeTeamId": 1, "awayTeamId": 2,
            "homeTeam": {"name": "Home"}, "awayTeam": {"name": "Away"},
        }
        detail = {
            **fixture, "gameType": {"name": "First Class"},
            "innings": [{"battingTeamId": 1, "bowlingTeamId": 2,
                         "batsmen": [{"batsmanId": 42, "runsScored": 17}]}],
        }
        card = {"fixture": detail, "players": [
            {"playerId": 42, "displayName": "Riley Kingsell", "teamId": 1},
        ]}
        row = CA.parse(fixture, card, {"riley kingsell": "Riley Kingsell"}, "2026-02-01")["riley kingsell"]
        self.assertEqual(row["format"], "FC")
        self.assertEqual(row["source_format_label"], "First Class")
        self.assertEqual(row["format_source"], "scorecard")

    def test_parse_rejects_scorecard_fixture_id_mismatch(self):
        fixture = {
            "id": 127, "startDateTime": "2026-01-02T00:00:00Z",
            "gameType": "T20 Domestic", "homeTeamId": 1, "awayTeamId": 2,
            "homeTeam": {"name": "Home"}, "awayTeam": {"name": "Away"},
        }
        detail = {**fixture, "id": 999, "innings": [{
            "battingTeamId": 1, "bowlingTeamId": 2,
            "batsmen": [{"batsmanId": 42, "runsScored": 17}],
        }]}
        card = {"fixture": detail, "players": [
            {"playerId": 42, "displayName": "Riley Kingsell", "teamId": 1},
        ]}
        self.assertEqual(CA.parse(fixture, card, {"riley kingsell": "Riley Kingsell"}, "2026-02-01"), {})

    def test_historical_multi_format_competitions_are_included(self):
        self.assertEqual(CA.KNOWN_MENS_MULTI_FORMAT_COMPETITIONS["2688"], "Sheffield Shield 2024-25")
        self.assertEqual(CA.KNOWN_MENS_MULTI_FORMAT_COMPETITIONS["3196"], "Sheffield Shield 2025-26")
        self.assertEqual(CA.KNOWN_MENS_MULTI_FORMAT_COMPETITIONS["2686"], "One-Day Cup 2024-25")
        self.assertEqual(CA.KNOWN_MENS_MULTI_FORMAT_COMPETITIONS["3194"], "One-Day Cup 2025-26")
        self.assertEqual(CA.KNOWN_MENS_MULTI_FORMAT_COMPETITIONS["4688"], "One-Day Cup 2026-27")
        self.assertEqual(CA.KNOWN_MENS_MULTI_FORMAT_COMPETITIONS["4689"], "Sheffield Shield 2026-27")

    def test_full_and_nickname_variants_resolve_to_published_squad_names(self):
        from scripts.player_name_aliases import canonical_player_name
        pairs = [
            ("Corey James Rocchiccioli", "Corey Rocchiccioli"),
            ("Bryce Alic Jackson", "Bryce Jackson"),
            ("Lachie Bangs", "Lachlan Bangs"),
            ("Mitchell Perry", "Mitch Perry"),
        ]
        for provider_name, squad_name in pairs:
            with self.subTest(provider_name=provider_name):
                self.assertEqual(canonical_player_name(provider_name), canonical_player_name(squad_name))

    def test_unmatched_identifier_is_not_fuzzy_matched(self):
        player, stats = CA.batting({"batsmanId": 999, "runsScored": 20}, {"42": "Riley Kingsell"})
        self.assertIsNone(player)
        self.assertIsNone(stats)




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
