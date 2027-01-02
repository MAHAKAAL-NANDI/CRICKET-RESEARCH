import re
import unittest
from pathlib import Path
from scripts.history_verification import build_verification, verify_record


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


    def test_ground_sample_matches_womens_fixture_gender(self):
        from scripts import fetch_cricsheet_histories as collector
        old_format, old_gender, old_archives = collector.TARGET_FORMAT, collector.TARGET_GENDER, collector.ARCHIVES
        try:
            collector.TARGET_FORMAT = "T20I"
            collector.TARGET_GENDER = "female"
            collector.ARCHIVES = [("Cricsheet Women T20 archive", "t20s_female_json.zip")]
            payload = {
                "info": {
                    "dates": ["2026-12-01"], "venue": "NWC Oval",
                    "gender": "female", "match_type": "T20",
                    "teams": ["Team A", "Team B"],
                    "outcome": {"winner": "Team A", "by": {"runs": 5}},
                },
                "innings": [
                    {"team": "Team A", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 10}, "batter": "A", "bowler": "B"}]}]},
                    {"team": "Team B", "overs": [{"over": 0, "deliveries": [{"runs": {"total": 5}, "batter": "B", "bowler": "A"}]}]},
                ],
            }
            row = collector.parse_ground_match(payload, "match.json", "Cricsheet Women T20 archive",
                "2026-12-29", "NWC Oval")
            self.assertIsNotNone(row)
            self.assertEqual(row["gender"], "female")
            wrong_gender = {**payload, "info": {**payload["info"], "gender": "male"}}
            self.assertIsNone(collector.parse_ground_match(wrong_gender, "mens.json",
                "Cricsheet men's T20 archive", "2026-12-29", "NWC Oval"))
        finally:
            collector.TARGET_FORMAT, collector.TARGET_GENDER, collector.ARCHIVES = old_format, old_gender, old_archives

    def test_mens_t20_fixture_label_is_normalized_and_other_formats_are_excluded(self):
        from scripts import fetch_cricsheet_histories as collector
        self.assertEqual(collector.normalize_target_format("Men's T20"), "T20")
        self.assertEqual(collector.normalize_target_format("Men's T20I"), "T20I")
        old_format, old_gender = collector.TARGET_FORMAT, collector.TARGET_GENDER
        try:
            collector.TARGET_FORMAT = collector.normalize_target_format("Men's T20")
            collector.TARGET_GENDER = "male"
            base = {
                "info": {
                    "dates": ["2026-01-01"],
                    "gender": "male",
                    "teams": ["Team A", "Team B"],
                    "players": {"Team A": ["Ashton Turner"], "Team B": ["Bowler"]},
                },
                "innings": [{
                    "team": "Team A",
                    "overs": [{"over": 0, "deliveries": [{
                        "batter": "Ashton Turner", "bowler": "Bowler",
                        "runs": {"batter": 12, "total": 12},
                    }]}],
                }],
            }
            odi = {**base, "info": {**base["info"], "match_type": "ODI"}}
            self.assertEqual(
                collector.parse_cricsheet_match(odi, "odi.json", "archive", "2026-12-30",
                                                {"ashton turner": "Ashton Turner"}),
                {},
            )
            domestic_t20 = {**base, "info": {**base["info"], "match_type": "T20 Domestic"}}
            parsed = collector.parse_cricsheet_match(
                domestic_t20, "t20.json", "archive", "2026-12-30",
                {"ashton turner": "Ashton Turner"},
            )
            self.assertEqual(parsed["ashton turner"]["format"], "T20")
        finally:
            collector.TARGET_FORMAT, collector.TARGET_GENDER = old_format, old_gender

    def test_cricsheet_merge_prioritizes_verified_rows_before_ten_record_limit(self):
        from scripts.fetch_cricsheet_histories import merge_records
        existing = []
        for i in range(10):
            row = {
                "date": f"2026-01-{i + 1:02d}", "opponent": f"Verified Opponent {i}",
                "format": "T20", "gender": "male", "match_id": f"verified-{i}",
                "source": "https://cricsheet.org/downloads/all_json.zip",
                "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"},
            }
            row["verification"] = build_verification(
                "cricsheet", row["source"], f"verified-{i}".encode(),
                "2026-12-25T00:00:00+00:00", row, "Example Player",
            )
            existing.append(row)
        newer_unverified = [
            {
                "date": f"2026-12-{i + 1:02d}", "opponent": f"Unverified Opponent {i}",
                "format": "T20", "gender": "male", "match_id": f"unverified-{i}",
                "source": "https://cricsheet.org/downloads/all_json.zip",
                "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"},
            }
            for i in range(10)
        ]
        merged = merge_records(newer_unverified, existing)
        self.assertEqual(len(merged), 10)
        self.assertTrue(all(verify_record(row, "Example Player")[0] for row in merged))

    def test_cricsheet_history_merge_keeps_two_opponents_on_the_same_date(self):
        from scripts.fetch_cricsheet_histories import merge_records
        first = {
            "date": "2026-01-01", "opponent": "Team B", "format": "T20",
            "match_id": "match-1", "source": "https://cricsheet.org/match-1",
            "batting": {"runs": 10}, "bowling": {"status": "did_not_bowl"},
        }
        second = {
            "date": "2026-01-01", "opponent": "Team C", "format": "T20",
            "match_id": "match-2", "source": "https://cricsheet.org/match-2",
            "batting": {"runs": 20}, "bowling": {"status": "did_not_bowl"},
        }
        merged = merge_records([first], [second])
        self.assertEqual(len(merged), 2)
        self.assertEqual({row["match_id"] for row in merged}, {"match-1", "match-2"})

if __name__ == "__main__":
    unittest.main()
