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
            "recent_matches": [{"match_id": "m1"}],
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


    def test_oli_patterson_three_match_t20_career_has_independent_audit(self):
        import json
        data_path = REPO_ROOT / "data" / "research.json"
        data = json.loads(data_path.read_text(encoding="utf-8"))
        player = next(
            p for team in data.get("teams", [])
            for p in team.get("players", [])
            if p.get("name") == "Oli Patterson"
        )
        valid, reason = validate_player_history_coverage(player)
        self.assertTrue(valid, reason)
        self.assertEqual(player["history_career_coverage"]["career_t20_appearances"], 3)
        self.assertEqual(player["history_verified_records"], 3)
        evidence_hosts = {item["source_url"].split("/")[2] for item in player["history_career_coverage"]["evidence"]}
        self.assertIn("www.cricket.com.au", evidence_hosts)
        self.assertIn("cricketarchive.com", evidence_hosts)

if __name__ == "__main__":
    unittest.main()
