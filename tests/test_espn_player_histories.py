import unittest

from scripts.fetch_espn_player_histories import (
    FORMAT_ALIASES,
    PROFILE_IDS,
    to_record,
)


class ESPNPlayerHistoryTests(unittest.TestCase):
    def test_current_bbl_squad_players_have_verified_profile_ids(self):
        expected = {
            "hugoburdon": "1292752",
            "reileymark": "1446917",
            "aidanoconnor": "1415033",
            "harrydixon": "1357423",
            "samelliott": "1219974",
            "matthennig": "1446921",
            "callumstow": "1446918",
            "jacobcumming": "1294587",
            "zaccumming": "1412752",
            "tobyhart": "1458143",
            "jarrodmckay": "1205097",
            "thomasoconnor": "1476858",
            "thornparkes": "1300569",
            "raunaqkapur": "1161034",
            "rhysmariu": "1193528",
            "campaul": "1410575",
            "mattrowe": "1412743",
            "matthenry": "506612",
            "willorourke": "1211825",
            "gusmckenzie": "1129664",
        }
        for name, player_id in expected.items():
            self.assertEqual(PROFILE_IDS[name][0], player_id)

    def test_other_t20_is_normalized_to_mens_t20(self):
        self.assertEqual(FORMAT_ALIASES["OTHERT20"], "T20")
        self.assertEqual(FORMAT_ALIASES["OTHER T20"], "T20")

    def test_other_t20_scorecard_becomes_a_verified_t20_history_record(self):
        row = {
            "match": "NT Strike vs ACT",
            "scorecard_url": (
                "https://www.cricinfo.com/series/top-end-t20-series-australia-2026-"
                "1548889/northern-territory-strike-vs-australian-capital-territory-"
                "13th-match-1549035/full-scorecard"
            ),
            "bat": "17*",
            "bowl": "2/16",
            "date": "24-Aug-2026",
            "ground": "Darwin",
            "format": "OTHERT20",
        }
        record = to_record(row, "2026-12-27", "Reiley Mark", "1446917")
        self.assertIsNotNone(record)
        self.assertEqual(record["format"], "T20")
        self.assertEqual(record["match_id"], "espn_scorecard:1549035")
        self.assertEqual(record["batting"]["runs"], 17)
        self.assertEqual(record["bowling"]["wickets"], 2)
        self.assertEqual(record["gender"], "male")

    def test_profile_match_is_kept_when_player_did_not_bat_or_bowl(self):
        row = {
            "match": "Thunder vs Sixers",
            "scorecard_url": (
                "https://www.cricinfo.com/series/big-bash-league-2026-27-"
                "1545470/sydney-thunder-vs-sydney-sixers-6th-match-1545503/full-scorecard"
            ),
            "bat": "--",
            "bowl": "--",
            "date": "18-Dec-2026",
            "ground": "Sydney",
            "format": "T20",
        }
        record = to_record(row, "2026-12-27", "Hugo Burdon", "1292752")
        self.assertIsNotNone(record)
        self.assertEqual(record["batting"], {"status": "did_not_bat"})
        self.assertEqual(record["bowling"], {"status": "did_not_bowl"})


if __name__ == "__main__":
    unittest.main()
