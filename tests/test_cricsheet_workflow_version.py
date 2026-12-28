import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

class GoogleOnlyWorkflowPolicyTests(unittest.TestCase):
    def test_build_refresh_gate_has_no_legacy_provider_versions(self):
        workflow=(ROOT/".github"/"workflows"/"build-report.yml").read_text(encoding="utf-8")
        self.assertIn("refresh=force or research_incomplete or (not fresh)",workflow)
        for marker in ("cricsheet_version","fenstats_version","cricket_australia_version","bigballsdata_current"):
            self.assertNotIn(marker,workflow)

    def test_setup_two_researches_every_published_squad_member_before_xi(self):
        google=(ROOT/"scripts"/"google_search_only.py").read_text(encoding="utf-8")
        workflow=(ROOT/".github"/"workflows"/"build-report.yml").read_text(encoding="utf-8")
        self.assertIn('for player in side.get("players",[]):',google)
        self.assertIn("Run Google Search-only research",workflow)
        self.assertIn("history_incomplete=any(not player_history_ready(p) for p in players)",workflow)
        self.assertNotIn("steps.refresh.outputs.refresh == 'true' && steps.refresh.outputs.xi_verified == 'true'",workflow)

    def test_legacy_cricsheet_collector_is_not_in_active_research_runner(self):
        runner=(ROOT/"scripts"/"run_section_collectors.py").read_text(encoding="utf-8")
        self.assertIn("google_search_only.py",runner)
        self.assertNotIn("fetch_cricsheet_histories.py",runner)

if __name__=="__main__":
    unittest.main()
