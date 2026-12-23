import unittest
from scripts.cleanup_completed_match import fixture_token
from scripts.delivery_guard import fixture_was_completed


class DeliveryGuardTests(unittest.TestCase):
    def test_exact_completed_fixture_is_suppressed_without_retaining_details(self):
        key = "India|Sri Lanka|2026-12-22"
        data = {"last_completed_fixture_cleanup": {"fixture_token": fixture_token(key)}}
        self.assertTrue(fixture_was_completed(data, key))
        self.assertFalse(fixture_was_completed(data, "India|Sri Lanka|2026-12-23"))

    def test_incomplete_cleanup_marker_is_not_trusted(self):
        data = {"last_completed_fixture_cleanup": {}}
        self.assertFalse(fixture_was_completed(data, "India|Sri Lanka|2026-12-22"))


if __name__ == "__main__":
    unittest.main()
