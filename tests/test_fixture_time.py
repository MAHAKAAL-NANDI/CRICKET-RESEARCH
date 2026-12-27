import unittest
from datetime import timedelta
from scripts.fixture_time import parse_fixture_kickoff


class FixtureTimeTests(unittest.TestCase):
    def test_twelve_hour_pm_time_is_not_truncated(self):
        value = parse_fixture_kickoff({"date": "2026-12-27", "time": "1:45 PM"})
        self.assertEqual((value.hour, value.minute), (13, 45))
        self.assertEqual(value.utcoffset(), timedelta(hours=5, minutes=30))

    def test_noon_and_midnight_are_parsed_correctly(self):
        noon = parse_fixture_kickoff({"date": "2026-12-27", "time": "12:35 PM"})
        midnight = parse_fixture_kickoff({"date": "2026-12-27", "time": "00:35"})
        self.assertEqual((noon.hour, noon.minute), (12, 35))
        self.assertEqual((midnight.hour, midnight.minute), (0, 35))

    def test_explicit_utc_is_preserved(self):
        value = parse_fixture_kickoff({"date": "2026-12-27", "time": "13:45 UTC"})
        self.assertEqual(value.utcoffset(), timedelta(0))


if __name__ == "__main__":
    unittest.main()
