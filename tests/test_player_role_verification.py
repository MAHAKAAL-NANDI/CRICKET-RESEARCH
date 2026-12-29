import unittest

from scripts.validate_research_ready import validate_player_role


class PlayerRoleVerificationTests(unittest.TestCase):
    def test_legacy_role_without_evidence_is_not_verified(self):
        player = {"name": "Example Player", "role": "Batter", "role_verified": True}
        ok, reason = validate_player_role(player)
        self.assertFalse(ok)
        self.assertIn("role_verified without valid", reason)

    def test_missing_role_source_blocks_even_if_category_is_allowlisted(self):
        player = {
            "name": "Example Player", "role_verified": True, "role_category": "Batter",
            "role_source_name": "Official team profile",
            "role_verified_at": "2026-12-28T12:00:00Z",
        }
        ok, reason = validate_player_role(player)
        self.assertFalse(ok)
        self.assertIn("marked role_verified without valid", reason)

    def test_unknown_role_category_is_rejected(self):
        player = {
            "name": "Example Player", "role_category": "Impact Player",
            "role_source_url": "https://team.example/player",
            "role_source_name": "Official team profile",
            "role_verified_at": "2026-12-28T12:00:00Z",
        }
        self.assertFalse(validate_player_role(player)[0])

    def test_naive_or_future_role_verification_timestamp_is_rejected(self):
        player = {
            "name": "Example Player", "role_verified": True,
            "role_category": "Batter",
            "role_source_url": "https://team.example/player",
            "role_source_name": "Official team profile",
            "role_verified_at": "2099-12-28T12:00:00Z",
        }
        ok, reason = validate_player_role(player)
        self.assertFalse(ok)
        self.assertIn("valid category/source/timestamp", reason)

    def test_valid_role_metadata_does_not_pass_when_flag_is_false(self):
        player = {
            "name": "Example Player", "role_verified": False,
            "role_category": "Batter",
            "role_source_url": "https://team.example/player",
            "role_source_name": "Official team profile",
            "role_verified_at": "2026-12-28T12:00:00Z",
        }
        ok, reason = validate_player_role(player)
        self.assertFalse(ok)
        self.assertIn("not explicitly True", reason)

    def test_sourced_allowlisted_role_passes(self):
        player = {
            "name": "Example Player", "role": "Batter", "role_verified": True,
            "role_category": "Batter",
            "role_source_url": "https://team.example/player",
            "role_source_name": "Official team profile",
            "role_verified_at": "2026-12-28T12:00:00Z",
        }
        ok, reason = validate_player_role(player)
        self.assertTrue(ok, reason)


if __name__ == "__main__":
    unittest.main()
