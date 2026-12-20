import unittest
from datetime import datetime, timezone

from scripts.select_next_fixture import load_manual_target

class ManualILT20FixtureTests(unittest.TestCase):
    def test_verified_final_override_has_correct_ist_time_and_official_urls(self):
        selected = load_manual_target(datetime(2026, 12, 20, 12, 30, tzinfo=timezone.utc))
        self.assertEqual(selected["team_1"], "Abu Dhabi Knight Riders")
        self.assertEqual(selected["team_2"], "Gulf Giants")
        self.assertEqual(selected["time"], "20:00 IST")
        self.assertEqual(selected["start_utc"], "2026-12-20T14:30:00Z")
        self.assertEqual(len(selected["ilt20_roster_urls"]), 2)
        self.assertTrue(all(url.startswith("https://www.ilt20.ae/team/") for url in selected["ilt20_roster_urls"]))
        self.assertEqual(selected["ilt20_squad_source_url"], "")
        self.assertEqual(len(selected["ilt20_rosters"]["Abu Dhabi Knight Riders"]),23)
        self.assertEqual(len(selected["ilt20_rosters"]["Gulf Giants"]),23)

if __name__ == "__main__":
    unittest.main()
