import unittest
from scripts.validate_research_ready import validate_player_history_coverage

class PlayerHistoryCoverageTests(unittest.TestCase):
    def player(self, count, status="partial_verified_history"):
        return {
            "name":"Example Player",
            "history_required_records":10,
            "history_status":status,
            "history_checked_at":"2026-12-22T09:00:00+00:00",
            "history_sources_checked":["https://example.com/scorecards"],
            "recent_matches":[{} for _ in range(count)],
        }

    def test_rejects_partial_history_even_when_sources_were_checked(self):
        ok, reason=validate_player_history_coverage(self.player(5))
        self.assertFalse(ok)
        self.assertIn("partial histories block report readiness", reason)

    def test_rejects_zero_records_even_after_sources_were_checked(self):
        ok, reason=validate_player_history_coverage(self.player(0,"no_verified_records_in_checked_sources"))
        self.assertFalse(ok)
        self.assertIn("no verified player-history records", reason)

    def test_accepts_explicitly_confirmed_no_prior_appearances_with_source_evidence(self):
        player=self.player(0,"no_prior_appearances_confirmed")
        player["history_no_appearances_evidence"]=[{"source_url":"https://example.com/player","source_name":"Official board profile","finding":"Verified no prior appearances"}]
        ok, reason=validate_player_history_coverage(player)
        self.assertTrue(ok, reason)

    def test_rejects_no_prior_appearances_without_source_evidence(self):
        ok, reason=validate_player_history_coverage(self.player(0,"no_prior_appearances_confirmed"))
        self.assertFalse(ok)
        self.assertIn("HTTPS evidence", reason)

    def test_rejects_partial_history_without_source_check(self):
        player=self.player(5)
        player["history_sources_checked"]=[]
        self.assertFalse(validate_player_history_coverage(player)[0])

    def test_rejects_reduced_target_and_inconsistent_full_history(self):
        player=self.player(5)
        player["history_required_records"]=5
        self.assertFalse(validate_player_history_coverage(player)[0])
        player=self.player(10,"partial_verified_history")
        self.assertFalse(validate_player_history_coverage(player)[0])

if __name__ == "__main__":
    unittest.main()
