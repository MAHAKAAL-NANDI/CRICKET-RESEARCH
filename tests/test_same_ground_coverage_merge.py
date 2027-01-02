import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from fetch_cricsheet_histories import (
    merge_same_ground_coverage, parse_statz_ground_team_counts,
    parse_ground_appearance,
)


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

    def test_statz_t20_venue_index_parses_team_appearance_counts(self):
        html = """
        <table>
          <tr><th>Side</th><th>P</th><th>W</th><th>L</th></tr>
          <tr><td>Sydney Sixers recent sample</td><td>3</td><td>2</td><td>1</td></tr>
          <tr><td>Adelaide Strikers recent sample</td><td>3</td><td>1</td><td>2</td></tr>
        </table>
        <table>
          <tr><th>Side</th><th>P</th><th>W</th><th>L</th></tr>
          <tr><td>Sydney Sixers Avg 153, Josh Philippe 193 runs</td><td>4</td><td>3</td><td>1</td></tr>
          <tr><td>Adelaide Strikers Avg 177, Matthew Short 166 runs</td><td>4</td><td>2</td><td>1</td></tr>
        </table>
        """
        self.assertEqual(
            parse_statz_ground_team_counts(html, ["Sydney Sixers", "Adelaide Strikers"]),
            {"Sydney Sixers": 4, "Adelaide Strikers": 4},
        )

    def test_ground_appearance_audit_counts_dls_and_no_result_before_exclusion(self):
        base = {
            "info": {
                "dates": ["2021-01-13"], "gender": "male", "match_type": "T20",
                "venue": "Manuka Oval, Canberra",
                "teams": ["Sydney Thunder", "Sydney Sixers"],
                "outcome": {"winner": "Sydney Sixers", "method": "D/L method"},
            },
            "innings": [],
        }
        dls = parse_ground_appearance(
            base, "12345.json", "2027-01-03",
            "Corroboree Group Manuka Oval, Canberra",
        )
        self.assertFalse(dls["eligible"])
        self.assertEqual(dls["exclusion_reason"], "DLS")
        no_result_payload = {
            "info": {
                **base["info"], "dates": ["2019-12-21"],
                "teams": ["Sydney Thunder", "Adelaide Strikers"],
                "outcome": {"result": "no result"},
            },
            "innings": [],
        }
        no_result = parse_ground_appearance(
            no_result_payload, "12346.json", "2027-01-03",
            "Corroboree Group Manuka Oval, Canberra",
        )
        self.assertFalse(no_result["eligible"])
        self.assertEqual(no_result["exclusion_reason"], "no_result_or_abandoned")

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
