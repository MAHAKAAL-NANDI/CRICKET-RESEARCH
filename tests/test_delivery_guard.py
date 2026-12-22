import unittest
from scripts.delivery_guard import fixture_was_completed


class DeliveryGuardTests(unittest.TestCase):
    def test_exact_completed_fixture_is_suppressed(self):
        data={"last_completed_fixture_cleanup": {
            "fixture_key":"India|Sri Lanka|2026-12-22",
            "completed_status":"complete",
            "completion_source":"https://www.cricbuzz.com/api/mcenter/comm/151646",
        }}
        self.assertTrue(fixture_was_completed(data,"India|Sri Lanka|2026-12-22"))

    def test_different_fixture_is_not_suppressed(self):
        data={"last_completed_fixture_cleanup": {
            "fixture_key":"India|Sri Lanka|2026-12-22",
            "completed_status":"complete",
            "completion_source":"https://www.cricbuzz.com/api/mcenter/comm/151646",
        }}
        self.assertFalse(fixture_was_completed(data,"India|Sri Lanka|2026-12-23"))

    def test_incomplete_cleanup_marker_is_not_trusted(self):
        data={"last_completed_fixture_cleanup":{"fixture_key":"India|Sri Lanka|2026-12-22"}}
        self.assertFalse(fixture_was_completed(data,"India|Sri Lanka|2026-12-22"))


if __name__ == "__main__":
    unittest.main()
