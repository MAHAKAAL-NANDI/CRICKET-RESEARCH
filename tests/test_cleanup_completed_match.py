import unittest
from scripts.cleanup_completed_match import cleanup


class CompletedMatchCleanupTests(unittest.TestCase):
    def fixture(self, status="live", source="Cricbuzz match centre"):
        return {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-20"},
            "teams": [{"name": "Team A", "players": []}],
            "official_playing_xi": {"status": "confirmed"},
            "published_squads": {"teams": {}},
            "image_preview_delivery": {"telegram_message_id": 9},
            "live_state": {"match_status": status, "status_source": source},
            "team_last_5": {"Team A": [{"date": "2026-12-19"}]},
            "h2h_last_5": [{"date": "2026-12-01"}],
        }

    def test_live_match_is_never_deleted(self):
        data = self.fixture()
        changed, _ = cleanup(data)
        self.assertFalse(changed)
        self.assertIn("target_match", data)
        self.assertIn("teams", data)

    def test_completed_match_bundle_is_removed_but_shared_research_survives(self):
        data = self.fixture("Completed")
        changed, _ = cleanup(data)
        self.assertTrue(changed)
        for key in ("target_match", "teams", "official_playing_xi", "published_squads", "image_preview_delivery", "live_state"):
            self.assertNotIn(key, data)
        self.assertEqual(data["team_last_5"]["Team A"][0]["date"], "2026-12-19")
        self.assertEqual(data["h2h_last_5"][0]["date"], "2026-12-01")
        self.assertEqual(data["last_completed_fixture_cleanup"]["fixture_key"], "Team A|Team B|2026-12-20")

    def test_missing_completion_source_is_fail_safe(self):
        data = self.fixture("Completed", "")
        changed, _ = cleanup(data)
        self.assertFalse(changed)
        self.assertIn("target_match", data)


if __name__ == "__main__":
    unittest.main()
