import unittest
import json
from pathlib import Path


from scripts.fetch_northern_territory_top_end_histories import (
    batting_stats,
    bowling_stats,
    parse_date,
    parse_record_table,
    scorecard_is_valid,
    fixture_snapshot_records,
)


class NorthernTerritoryTopEndHistoryTests(unittest.TestCase):

    def test_fixture_snapshot_accepts_www_host_and_keeps_valid_records_granularly(self):
        snapshot_path = Path(__file__).resolve().parents[1] / "data" / "evidence" / "perth-scorchers-sydney-thunder-2026-12-30-player-history-snapshots.json"
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        player = {"name": "Joel Curtis"}
        accepted = fixture_snapshot_records(snapshot, player, "2026-12-30")
        self.assertIn("cricclubs_ntd:1152", {row["match_id"] for row in accepted})
        self.assertGreater(len(accepted), 1)

        # One corrupted row must be excluded without discarding its valid siblings.
        altered = json.loads(json.dumps(snapshot))
        altered["players"]["Joel Curtis"][0]["source_digest"] = "0" * 64
        filtered = fixture_snapshot_records(altered, player, "2026-12-30")
        self.assertEqual(len(filtered), len(accepted) - 1)

    def test_parses_player_batting_record_and_real_scorecard_id(self):
        html = """
        <table>
          <tr><th>No.</th><th>Match Date</th><th>Team</th><th>Against</th>
          <th>Winner</th><th>Batting Position</th><th>Runs</th><th>Balls</th>
          <th>SR</th><th>4's</th><th>6's</th><th>Points</th><th>Scorecard</th></tr>
          <tr><td>1</td><td>08/19/2025</td><td>Perth Scorchers</td>
          <td>Adelaide Strikers</td><td>Adelaide Strikers</td><td>9</td>
          <td><b>11*</b></td><td>7</td><td>157.14</td><td>1</td><td>0</td>
          <td>18</td><td><a href="/NTD/viewScorecard.do?matchId=1112&clubId=1001105">Scorecard</a></td></tr>
        </table>
        """
        rows = parse_record_table(html, "batting")
        self.assertEqual(list(rows), ["1112"])
        row = rows["1112"]
        self.assertEqual(parse_date(row["date"]), "2025-08-19")
        self.assertEqual(row["opponent"], "Adelaide Strikers")
        self.assertEqual(batting_stats(row["batting"])["runs"], 11)
        self.assertTrue(batting_stats(row["batting"])["not_out"])

    def test_parses_bowling_figures_and_overs(self):
        stats = bowling_stats({
            "overs_text": "3.4", "runs_text": "32", "wickets_text": "0",
        })
        self.assertEqual(stats["overs"], "3.4")
        self.assertEqual(stats["runs"], 32)
        self.assertEqual(stats["wickets"], 0)
        self.assertEqual(stats["economy"], 8.73)

    def test_dnb_and_did_not_bowl_are_explicit(self):
        self.assertEqual(
            batting_stats({"runs_text": "DNB", "balls_text": "DNB"}),
            {"status": "did_not_bat"},
        )
        self.assertEqual(bowling_stats({}), {"status": "did_not_bowl"})

    def test_scorecard_requires_exact_player_top_end_t20_and_completed_result(self):
        valid = "<h1>2025 Top End T20 Series</h1><p>Albert Esterhuysen</p><p>Perth Scorchers won by 5 wickets</p>"
        self.assertTrue(scorecard_is_valid(valid, "Albert Esterhuysen"))
        self.assertFalse(scorecard_is_valid(valid, "Joel Curtis"))
        self.assertFalse(scorecard_is_valid(valid.replace("Top End T20", "Sheffield Shield"), "Albert Esterhuysen"))
        self.assertFalse(scorecard_is_valid(
            "<h1>Top End T20 Series</h1><p>Albert Esterhuysen</p><p>No Result</p>",
            "Albert Esterhuysen",
        ))
        self.assertFalse(scorecard_is_valid(
            "<h1>Top End T20 Series</h1><p>Albert Esterhuysen</p><p>Team A won by 4 runs (DLS method)</p>",
            "Albert Esterhuysen",
        ))


if __name__ == "__main__":
    unittest.main()
