import unittest
from scripts.cleanup_completed_match import cleanup, fixture_token


class CompletedMatchCleanupTests(unittest.TestCase):
    def fixture(self, status="live", provider_status="In Progress", source=True):
        match_id = "123456"
        return {
            "target_match": {
                "team_1": "Team A", "team_2": "Team B",
                "date": "2026-12-20", "cricbuzz_match_id": match_id,
            },
            "teams": [{"name": "Team A", "players": []}],
            "official_playing_xi": {"status": "confirmed"},
            "published_squads": {"teams": {}},
            "image_preview_delivery": {"telegram_message_id": 9},
            "live_state": {
                "match_status": status, "provider_status": provider_status,
                "cricbuzz_match_id": match_id,
                "status_source": f"https://www.cricbuzz.com/api/mcenter/comm/{match_id}" if source else "",
            },
            "team_last_5": {"Team A": [{"date": "2026-12-19"}]},
            "h2h_last_5": [{"date": "2026-12-01"}],
            "venue_last_10_matches": [{"date": "2026-12-01", "score": "100 vs 99"}],
            "same_ground_last_5": {"matches": [{"date": "2026-12-01"}]},
            "betfair_volume": 12345,
            "archive_previous_target": {"team_1": "Team A", "team_2": "Team B"},
        }

    def test_live_match_is_never_deleted(self):
        data = self.fixture()
        changed, _ = cleanup(data)
        self.assertFalse(changed)
        self.assertIn("target_match", data)

    def test_completed_match_purges_all_match_research(self):
        data = self.fixture("completed", "Complete")
        changed, _ = cleanup(data)
        self.assertTrue(changed)
        self.assertEqual(set(data), {"last_completed_fixture_cleanup"})
        marker = data["last_completed_fixture_cleanup"]
        self.assertEqual(set(marker), {"fixture_token", "cleaned_at"})
        self.assertEqual(marker["fixture_token"], fixture_token("Team A|Team B|2026-12-20"))
        self.assertNotIn("Team A", repr(data))
        self.assertNotIn("Team B", repr(data))
        self.assertNotIn("2026-12-20", repr(data))
        self.assertNotIn("123456", repr(data))
        self.assertNotIn("12345", repr(data))

    def test_pending_result_text_is_not_terminal(self):
        data = self.fixture("completed", "Result pending")
        changed, _ = cleanup(data)
        self.assertFalse(changed)
        self.assertIn("target_match", data)

    def test_mismatched_match_id_is_fail_safe(self):
        data = self.fixture("completed", "Complete")
        data["live_state"]["cricbuzz_match_id"] = "999999"
        changed, _ = cleanup(data)
        self.assertFalse(changed)
        self.assertIn("target_match", data)

    def test_missing_completion_source_is_fail_safe(self):
        data = self.fixture("completed", "Complete", source=False)
        changed, _ = cleanup(data)
        self.assertFalse(changed)
        self.assertIn("target_match", data)


if __name__ == "__main__":
    unittest.main()
