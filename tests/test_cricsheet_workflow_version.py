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


if __name__ == "__main__":
    unittest.main()
