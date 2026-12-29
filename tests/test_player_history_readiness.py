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
            "history_sources_checked": ["Cricsheet", "OpenCricket"],
        }
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("no verified player-history records", reason)

    def test_sourced_partial_history_is_blocked(self):
        player = {
            "name": "Example Player",
            "history_required_records": 10,
            "recent_matches": [{"match_id": "m1", "source_url": "https://archive.example/m1",
                "source_name": "Verified archive", "match_date": "2026-12-01",
                "fetched_at": "2026-12-24T08:00:00+00:00"}],
            "history_status": "partial_verified_history",
            "history_checked_at": "2026-12-24T08:00:00+00:00",
            "history_sources_checked": ["Cricsheet"],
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
            "history_sources_checked": ["Official board player profile"],
            "history_no_appearances_evidence": [{"source_url":"https://www.cricket.com.au/players/example","source_name":"Official board player profile","finding":"No T20 appearances listed"}, {"source_url":"https://www.espncricinfo.com/cricketers/example","source_name":"Independent career statistics","finding":"No senior T20 appearances recorded"}],
        }
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("no verified player-history records", reason)

    def test_supplemental_collectors_research_published_squads_before_xi(self):
        root = Path(__file__).resolve().parents[1]
        paths = [
            "scripts/fetch_cricbuzz_player_histories.py",
            "scripts/fetch_opencricket_profiles.py",
            "scripts/fetch_bigballsdata_histories.py",
            "scripts/fetch_cricket_australia_histories.py",
            "scripts/fetch_tigzig_odi_histories.py",
        ]
        for relative in paths:
            with self.subTest(collector=relative):
                source = (root / relative).read_text(encoding="utf-8")
                self.assertNotIn("deferred until first-party official XI verification", source.casefold())
                self.assertNotIn("deferred_until_official_xi", source.casefold())
                self.assertNotIn("return 0\n    target = data.get(\"target_match\")", source)

if __name__ == "__main__":
    unittest.main()
