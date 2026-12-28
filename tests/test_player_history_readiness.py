import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from validate_research_ready import validate_player_history_coverage

class PlayerHistoryReadinessTests(unittest.TestCase):
    def test_empty_history_is_not_complete_even_if_sources_were_checked(self):
        player = {
            "name": "Example Player",
            "history_required_records": 10,
            "recent_matches": [],
            "history_status": "no_verified_records_in_checked_sources",
            "history_checked_at": "2026-12-24T08:00:00+00:00",
            "history_sources_checked": ["Google Search"],
        }
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("no verified player-history records", reason)

    def test_sourced_partial_history_is_blocked(self):
        player = {
            "name": "Example Player",
            "history_required_records": 10,
            "recent_matches": [{"match_id": "m1"}],
            "history_status": "partial_verified_history",
            "history_checked_at": "2026-12-24T08:00:00+00:00",
            "history_sources_checked": ["Google Search"],
        }
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("partial histories block report readiness", reason)

    def test_verified_no_prior_appearances_still_blocks_empty_final_history(self):
        player = {
            "name": "Debutant",
            "history_required_records": 10,
            "recent_matches": [],
            "history_status": "no_prior_appearances_confirmed",
            "history_checked_at": "2026-12-24T08:00:00+00:00",
            "history_sources_checked": ["Google Search"],
            "history_no_appearances_evidence": [{"source_url":"https://www.google.com/search?q=player+no+appearances","source_name":"Google Search","finding":"No T20 appearances listed"}, {"source_url":"https://www.google.com/search?q=player+career+check","source_name":"Google Search","finding":"No senior T20 appearances recorded"}],
        }
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("no verified player-history records", reason)

    def test_active_runner_researches_published_squad_members_with_google_only(self):
        root=Path(__file__).resolve().parents[1]
        runner=(root/"scripts"/"run_section_collectors.py").read_text(encoding="utf-8")
        collector=(root/"scripts"/"google_search_only.py").read_text(encoding="utf-8")
        self.assertIn("google_search_only.py",runner)
        self.assertIn('q["player:"+name]',collector)
        self.assertNotIn("fetch_cricbuzz_player_histories.py",runner)
        self.assertNotIn("fetch_opencricket_profiles.py",runner)

    def test_oli_patterson_legacy_history_is_not_google_verified(self):
        import json
        data_path = REPO_ROOT / "data" / "research.json"
        data = json.loads(data_path.read_text(encoding="utf-8"))
        player = next(
            p for team in data.get("teams", [])
            for p in team.get("players", [])
            if p.get("name") == "Oli Patterson"
        )
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("short-career coverage requires at least two distinct Google Search", reason)

if __name__ == "__main__":
    unittest.main()
