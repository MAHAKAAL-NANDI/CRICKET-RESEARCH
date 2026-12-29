import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.update_player_history_ledger import refresh_player_history_ledger, validate_player_history_ledger


def make_records(count):
    return [
        {
            "date": f"2026-12-{index:02d}", "opponent": f"Opponent {index}",
            "format": "T20", "gender": "male", "match_id": f"match-{index}",
            "source": f"https://scorecards.example/match-{index}",
            "batting": {"runs": index}, "bowling": {"status": "did_not_bowl"},
        }
        for index in range(1, count + 1)
    ]


class PlayerHistoryLedgerTests(unittest.TestCase):
    def test_partial_player_is_persisted_as_retry_required_on_provider_throttle(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "google_player_history_failures": {"Player A": "Google returned no usable candidates"},
            "espncricinfo_direct_failures": {"Player A": "HTTP Error 403: Forbidden"},
            "teams": [{"name": "A", "players": [{
                "name": "Player A", "recent_matches": make_records(4),
                "history_status": "partial_verified_history",
                "history_required_records": 10,
                "history_sources_checked": ["Cricsheet"],
            }]}],
        }
        refresh_player_history_ledger(data, "2026-12-29T00:00:00+00:00")
        player = data["teams"][0]["players"][0]
        self.assertEqual(player["history_recovery"]["status"], "RETRY_REQUIRED")
        self.assertEqual(player["history_recovery"]["verified_records"], 4)
        self.assertEqual(player["history_recovery"]["next_action"], "retry_failed_provider_or_use_another_source")
        self.assertFalse(data["player_history_ledger"]["complete"])

    def test_ambiguous_identity_is_not_misclassified_as_a_transient_provider_failure(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "espncricinfo_direct_failures": {"Player A": "Google did not identify one unambiguous ESPN player profile"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": [],
                "history_status": "no_verified_records_in_checked_sources"}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "IDENTITY_UNVERIFIED")

    def test_ten_verified_records_are_complete_only_with_validated_history_status(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": make_records(10),
                "history_status": "complete_last_10", "history_required_records": 10}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "COMPLETE")
        self.assertTrue(data["player_history_ledger"]["complete"])

    def test_empty_squad_is_never_marked_complete(self):
        data = {"target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"}, "teams": []}
        refresh_player_history_ledger(data)
        self.assertFalse(data["player_history_ledger"]["complete"])
        self.assertEqual(data["player_history_ledger"]["published_squad_player_count"], 0)

    def test_ledger_validator_rejects_missing_ledger_and_wrong_fixture(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{"name": "Player A"}]},
                      {"name": "B", "players": [{"name": "Player B"}]}],
        }
        ok, reason = validate_player_history_ledger(data)
        self.assertFalse(ok)
        self.assertIn("different fixture or is missing", reason)

    def test_ledger_validator_requires_every_player_to_be_complete(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [
                {"name": "A", "players": [{"name": "Player A", "recent_matches": make_records(10),
                    "history_status": "complete_last_10", "history_recovery": {
                        "target_match_key": "A|B|2026-12-30", "status": "COMPLETE",
                        "verified_records": 10, "required_records": 10}}]},
                {"name": "B", "players": [{"name": "Player B", "recent_matches": make_records(4),
                    "history_status": "partial_verified_history", "history_recovery": {
                        "target_match_key": "A|B|2026-12-30", "status": "RETRY_REQUIRED",
                        "verified_records": 4, "required_records": 10}}]},
            ],
            "player_history_ledger": {
                "target_match_key": "A|B|2026-12-30", "published_squad_player_count": 2,
                "status_counts": {"COMPLETE": 1, "AUDITED_SHORT_CAREER": 0,
                    "INCOMPLETE": 0, "RETRY_REQUIRED": 1, "IDENTITY_UNVERIFIED": 0},
                "complete": False,
            },
        }
        ok, reason = validate_player_history_ledger(data)
        self.assertFalse(ok)
        self.assertIn("ledger is incomplete", reason)

    def test_partial_records_are_never_promoted_to_complete(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": make_records(3),
                "history_status": "partial_verified_history", "history_required_records": 10}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "INCOMPLETE")
        self.assertFalse(data["player_history_ledger"]["complete"])


if __name__ == "__main__":
    unittest.main()
