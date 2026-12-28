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


    def test_published_squad_history_refresh_is_not_blocked_on_official_xi(self):
        collector = (ROOT / "scripts" / "fetch_cricsheet_histories.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "build-report.yml").read_text(encoding="utf-8")
        self.assertIn("Official XI pending; collecting histories for every published-squad member.", collector)
        self.assertIn("squad_history_unchecked = any(", collector)
        self.assertIn("history_incomplete=any(not player_history_ready(p) for p in players)", workflow)
        self.assertNotIn("steps.refresh.outputs.refresh == 'true' && steps.refresh.outputs.xi_verified == 'true'", workflow)


    def test_mens_ground_sample_is_collected_for_womens_target_fixture(self):
        from scripts import fetch_cricsheet_histories as collector
        old_format, old_gender, old_archives = collector.TARGET_FORMAT, collector.TARGET_GENDER, collector.ARCHIVES
        try:
            collector.TARGET_FORMAT = "T20I"
            collector.TARGET_GENDER = "female"
            collector.ARCHIVES = [("Cricsheet men's T20 archive", "t20s_male_json.zip")]
            payload = {
                "info": {
                    "dates": ["2026-12-01"], "venue": "NWC Oval",
                    "gender": "male", "match_type": "T20",
                    "teams": ["Team A", "Team B"],
                    "outcome": {"winner": "Team A", "by": {"runs": 5}},
                },
                "innings": [
                    {"team": "Team A", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 10}, "batter": "A", "bowler": "B"}]}]},
                    {"team": "Team B", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 5}, "batter": "B", "bowler": "A"}]}]},
                ],
            }
            row = collector.parse_ground_match(payload, "match.json", "Cricsheet men's T20 archive",
                "2026-12-29", "NWC Oval")
            self.assertIsNotNone(row)
            self.assertEqual(row["gender"], "male")
        finally:
            collector.TARGET_FORMAT, collector.TARGET_GENDER, collector.ARCHIVES = old_format, old_gender, old_archives

if __name__ == "__main__":
    unittest.main()
