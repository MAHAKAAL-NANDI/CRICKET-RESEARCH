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

    def test_unmatched_identifier_is_not_fuzzy_matched(self):
        player, stats = CA.batting({"batsmanId": 999, "runsScored": 20}, {"42": "Riley Kingsell"})
        self.assertIsNone(player)
        self.assertIsNone(stats)


if __name__ == "__main__":
    unittest.main()
