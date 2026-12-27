import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from fetch_cricsheet_histories import merge_same_ground_coverage


def row(team, opponent, date, match_id):
    return {
        "date": date,
        "teams": f"{team} vs {opponent}",
        "score": "150/4 (20.0) vs 140/8 (20.0)",
        "result": f"{team} won by 10 runs",
        "venue": "Ground X",
        "format": "T20I",
        "gender": "male",
        "source": "https://www.espncricinfo.com/records/ground/team-match-results/ground-x",
        "match_id": match_id,
        "team": team,
        "opponent": opponent,
    }


class SameGroundCoverageMergeTests(unittest.TestCase):
    def test_preserves_exhaustive_audit_when_team_has_fewer_than_five_appearances(self):
        existing = {
            "verified": False,
            "coverage_complete": True,
            "coverage_source_url": "https://www.espncricinfo.com/records/ground/team-match-results/ground-x",
            "coverage_by_team": {"A": 5, "B": 3},
            "by_team": {
                "A": [row("A", "X" + str(i), f"2025-0{i+1}-01", f"a{i}") for i in range(5)],
                "B": [row("B", "Y" + str(i), f"2025-0{i+1}-01", f"b{i}") for i in range(3)],
            },
        }
        discovered = [
            {k: v for k, v in row("A", "New Opponent", "2026-01-01", "a-new").items()
             if k not in {"team", "opponent"}},
            {k: v for k, v in row("B", "New Opponent", "2026-01-02", "b-new").items()
             if k not in {"team", "opponent"}},
        ]
        result = merge_same_ground_coverage(existing, discovered, ["A", "B"])
        self.assertTrue(result["verified"])
        self.assertEqual(len(result["by_team"]["A"]), 5)
        self.assertEqual(len(result["by_team"]["B"]), 3)
        self.assertEqual(result["by_team"]["B"][0]["match_id"], "b-new")
        self.assertEqual(result["coverage_by_team"], {"A": 5, "B": 3})

    def test_does_not_mark_rows_verified_without_exhaustive_source_audit(self):
        existing = {
            "by_team": {
                "A": [row("A", "X", "2025-01-01", "a1")],
                "B": [row("B", "Y", "2025-01-02", "b1")],
            },
        }
        result = merge_same_ground_coverage(existing, [], ["A", "B"])
        self.assertFalse(result["verified"])

    def test_audit_count_must_reconcile_with_retained_rows(self):
        existing = {
            "coverage_complete": True,
            "coverage_source_url": "https://www.espncricinfo.com/records/ground/team-match-results/ground-x",
            "coverage_by_team": {"A": 2, "B": 1},
            "by_team": {
                "A": [row("A", "X", "2025-01-01", "a1")],
                "B": [row("B", "Y", "2025-01-02", "b1")],
            },
        }
        result = merge_same_ground_coverage(existing, [], ["A", "B"])
        self.assertFalse(result["verified"])


if __name__ == "__main__":
    unittest.main()
