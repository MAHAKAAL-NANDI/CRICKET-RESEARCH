import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CricsheetWorkflowVersionTests(unittest.TestCase):
    def test_refresh_gate_matches_collector_schema_version(self):
        collector = (ROOT / "scripts" / "fetch_cricsheet_histories.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "build-report.yml").read_text(encoding="utf-8")

        match = re.search(r'data\.get\("cricsheet_history_version"\)\s*==\s*(\d+)', collector)
        self.assertIsNotNone(match, "Collector must declare its Cricsheet history schema version.")
        version = match.group(1)
        self.assertRegex(
            collector,
            rf'data\["cricsheet_history_version"\]\s*=\s*{version}\b',
            "Collector's stored schema version must match its accepted version.",
        )
        self.assertIn(
            f"(cricsheet_version != {version})",
            workflow,
            "Build workflow refresh gate must match the collector schema version.",
        )

    def test_setup_two_published_squad_history_refresh_is_not_blocked_on_official_xi(self):
        collector = (ROOT / "scripts" / "fetch_cricsheet_histories.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "build-report.yml").read_text(encoding="utf-8")
        self.assertIn("Setup 2: official XI pending; collecting histories for every published-squad member.", collector)
        self.assertIn("squad_history_unchecked = any(", collector)
        self.assertIn("history_incomplete=any(not player_history_ready(p) for p in players)", workflow)
        self.assertNotIn("steps.refresh.outputs.refresh == 'true' && steps.refresh.outputs.xi_verified == 'true'", workflow)


if __name__ == "__main__":
    unittest.main()
