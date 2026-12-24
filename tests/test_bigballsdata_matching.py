import unittest

from scripts.fetch_bigballsdata_histories import build_match_records, build_players_by_name


class BigBallsDataMatchingTests(unittest.TestCase):
    def test_unique_first_initial_alias_matches_full_roster_name(self):
        player = {"name": "Josh Philippe"}
        mapping = build_players_by_name([player])
        self.assertIs(mapping["j philippe"], player)
        self.assertIs(mapping["josh philippe"], player)

    def test_ambiguous_initial_alias_is_not_mapped(self):
        first = {"name": "Josh Philippe"}
        second = {"name": "Jake Philippe"}
        mapping = build_players_by_name([first, second])
        self.assertNotIn("j philippe", mapping)
        self.assertIs(mapping["josh philippe"], first)
        self.assertIs(mapping["jake philippe"], second)

    def test_nested_stats_innings_envelope_is_supported(self):
        player = {"name": "Josh Philippe"}
        match = {
            "id": "match-1",
            "home": "Sydney Sixers",
            "away": "Brisbane Heat",
            "kickoff_utc": "2026-12-20T09:00:00Z",
            "status": "finished",
            "league": "Big Bash League",
            "venue": "Sydney Cricket Ground",
        }
        scorecard = {
            "data": {
                "stats": {
                    "innings": [{
                        "batting_team": {"name": "Sydney Sixers"},
                        "batting": [{
                            "player_name": "J Philippe", "runs": 24, "balls": 15,
                            "fours": 2, "sixes": 1, "strike_rate": "160.00",
                        }],
                        "bowling": [],
                    }]
                }
            },
            "meta": {"available": True},
        }
        records, status = build_match_records(
            match, scorecard, build_players_by_name([player]), "2026-12-26",
            "Big Bash League",
        )
        self.assertEqual(status, "ok")
        self.assertIn(id(player), records)
        self.assertEqual(records[id(player)]["batting"]["runs"], 24)


if __name__ == "__main__":
    unittest.main()
