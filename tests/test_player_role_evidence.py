import unittest

from scripts.fetch_match_squads import build_role_info
from scripts.render_template_image import normalize_player_role


class PlayerRoleEvidenceTests(unittest.TestCase):
    def test_role_config_without_source_evidence_is_unverified(self):
        result = build_role_info("Batter", {"name": "Example Player"})
        self.assertFalse(result["verified"])
        self.assertEqual(result["role"], "Unverified")
        self.assertIsNone(result["role_source_url"])

    def test_allowlisted_role_with_https_source_and_timestamp_is_verified(self):
        result = build_role_info("Batter", {
            "name": "Example Player",
            "role_category": "Batsman",
            "role_source_url": "https://www.cricket.com.au/players/example",
            "role_source_name": "Cricket Australia player profile",
            "role_verified_at": "2026-12-30T12:00:00Z",
        })
        self.assertTrue(result["verified"])
        self.assertEqual(result["role"], "Batsman")
        self.assertEqual(result["role_category"], "Batsman")

    def test_invalid_source_or_timestamp_never_marks_role_verified(self):
        cases = [
            {"role_category": "Batter", "role_source_name": "Official profile",
             "role_verified_at": "2026-12-30T12:00:00Z"},
            {"role_category": "Batter", "role_source_url": "http://example.com/player",
             "role_source_name": "Official profile", "role_verified_at": "2026-12-30T12:00:00Z"},
            {"role_category": "Batter", "role_source_url": "https://example.com/player",
             "role_source_name": "Official profile", "role_verified_at": "2026-12-30T12:00:00"},
            {"role_category": "Batter", "role_source_url": "https://example.com/player",
             "role_source_name": "Official profile", "role_verified_at": "2099-12-30T12:00:00Z"},
            {"role_category": "Unknown Role", "role_source_url": "https://example.com/player",
             "role_source_name": "Official profile", "role_verified_at": "2026-12-30T12:00:00Z"},
        ]
        for metadata in cases:
            with self.subTest(metadata=metadata):
                result = build_role_info("Batter", {"name": "Example Player", **metadata})
                self.assertFalse(result["verified"])
                self.assertEqual(result["role"], "Unverified")

    def test_renderer_does_not_assume_missing_role_verified_flag_is_true(self):
        self.assertEqual(normalize_player_role("Batter"), "Role unverified")
        self.assertEqual(normalize_player_role("Bowler", None), "Role unverified")
        self.assertEqual(normalize_player_role("Batter", False), "Role unverified")

    def test_renderer_uses_only_verified_roles_in_approved_order_groups(self):
        self.assertEqual(normalize_player_role("Batsman", True), "Batsman")
        self.assertEqual(normalize_player_role("Wicketkeeper", True), "Batsman")
        self.assertEqual(normalize_player_role("All-rounder", True), "All rounder")
        self.assertEqual(normalize_player_role("Bowler", True), "Bowler")


if __name__ == "__main__":
    unittest.main()
