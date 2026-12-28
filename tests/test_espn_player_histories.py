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
        }
        for name, player_id in expected.items():
            self.assertEqual(PROFILE_IDS[name][0], player_id)

    def test_run490_bbl_players_have_verified_cricinfo_profile_ids(self):
        expected = {
            "olipatterson": "1451793",
            "callumvidler": "1357426",
            "lachlanbangs": "1295054",
            "mitchellperry": "1088619",
        }
        for name, player_id in expected.items():
            self.assertEqual(PROFILE_IDS[name][0], player_id)

    def test_it20_alias_is_normalized_to_t20i(self):
        self.assertEqual(FORMAT_ALIASES["IT20"], "T20I")

    def test_other_t20_is_normalized_to_mens_t20(self):
        self.assertEqual(FORMAT_ALIASES["OTHERT20"], "T20")
        self.assertEqual(FORMAT_ALIASES["OTHER T20"], "T20")

    def test_cricinfo_scorecard_domain_is_accepted_and_profile_url_is_current(self):
        row = {
            "match": "Heat vs Stars",
            "scorecard_url": "https://www.cricinfo.com/series/example-1/heat-vs-stars-2nd-match-2/full-scorecard",
            "bat": "--", "bowl": "4/35", "date": "20-Dec-2026",
            "ground": "Melbourne", "format": "T20",
        }
        record = to_record(
            row, "2026-12-28", "Callum Vidler", "1357426",
            profile_url="https://www.cricinfo.com/cricketers/callum-vidler-1357426",
        )
        self.assertIsNotNone(record)
        self.assertEqual(record["source"], row["scorecard_url"])
        self.assertEqual(record["player_profile"], "https://www.cricinfo.com/cricketers/callum-vidler-1357426")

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
