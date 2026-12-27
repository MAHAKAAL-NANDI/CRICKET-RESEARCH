import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import aggregate_player_histories as aggregator


class PlayerHistoryAggregatorTests(unittest.TestCase):
    def row(self, day, opponent, match_id, source, fmt="T20", gender="male", runs=20):
        return {
            "date": day, "opponent": opponent, "match_id": match_id,
            "format": fmt, "gender": gender, "source": source,
            "batting": {"runs": runs}, "bowling": {"status": "did_not_bowl"},
        }

    def test_merges_provider_duplicates_and_retains_latest_ten_eligible_t20(self):
        player = {"name": "Player A", "recent_matches": []}
        for day in range(1, 13):
            date = f"2026-11-{day:02d}"
            player["recent_matches"].append(self.row(
                date, f"Opponent {day}", f"espn-{day}",
                f"https://www.espncricinfo.com/scorecard/{day}",
            ))
            if day == 12:
                player["recent_matches"].append(self.row(
                    date, f"Opponent {day}", "cb-12",
                    "https://www.cricbuzz.com/scorecard/12", runs=25,
                ))
        player["recent_matches"].append(self.row(
            "2026-11-13", "ODI Opponent", "odi-1",
            "https://www.espncricinfo.com/scorecard/odi", fmt="ODI",
        ))
        player["recent_matches"].append(self.row(
            "2026-11-14", "Women Opponent", "women-1",
            "https://www.espncricinfo.com/scorecard/w", gender="female",
        ))
        player["recent_matches"].append(self.row(
            "2026-12-01", "Future Opponent", "future-1",
            "https://www.espncricinfo.com/scorecard/future",
        ))

        coverage = aggregator.aggregate_player(player, "2026-12-01")
        self.assertEqual(len(player["recent_matches"]), 10)
        self.assertEqual(player["recent_matches"][0]["date"], "2026-11-12")
        self.assertEqual(player["recent_matches"][0]["batting"]["runs"], 20)
        self.assertEqual(len(player["recent_matches"][0]["sources"]), 2)
        self.assertEqual(coverage["retained_latest_appearances"], 10)
        self.assertTrue(coverage["complete_last_10"])
        self.assertEqual(player["history_status"], "complete_last_10")

    def test_rejects_rows_without_https_source_or_required_scorecard_stats(self):
        player = {"name": "Player B", "recent_matches": [
            self.row("2026-11-01", "A", "1", "http://bad.example/1"),
            dict(self.row("2026-11-02", "B", "2", "https://example.com/2"), bowling={}),
            dict(self.row("2026-11-03", "C", "3", "https://example.com/3"), batting={}),
        ]}
        coverage = aggregator.aggregate_player(player, "2026-12-01")
        self.assertEqual(coverage["retained_latest_appearances"], 0)
        self.assertEqual(player["history_status"], "no_verified_records_in_checked_sources")

    def test_preserves_verified_zero_t20_career(self):
        player = {
            "name": "Debutant",
            "recent_matches": [],
            "history_status": "no_prior_appearances_confirmed",
            "history_required_records": 10,
            "history_verified_records": 0,
            "history_career_coverage": {
                "career_t20_appearances": 0,
                "verified_match_records": 0,
                "coverage_complete": True,
                "evidence": [
                    {"source_url": "https://archive.nzc.nz/Players/example.html",
                     "source_name": "NZC official career archive", "finding": "No T20 career listed."},
                    {"source_url": "https://cricsheet.org/downloads/all_json.zip",
                     "source_name": "Cricsheet men's T20 archive", "finding": "No matching appearance found."},
                ],
            },
        }
        coverage = aggregator.aggregate_player(player, "2026-12-01")
        self.assertTrue(coverage["complete_short_career"])
        self.assertEqual(coverage["retained_latest_appearances"], 0)
        self.assertEqual(player["history_status"], "no_prior_appearances_confirmed")

    def test_main_processes_every_published_squad_player_without_xi_filter(self):
        payload = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-01", "format": "T20"},
            "teams": [
                {"name": "A", "players": [{"name": "A1", "recent_matches": []}, {"name": "A2", "recent_matches": []}]},
                {"name": "B", "players": [{"name": "B1", "recent_matches": []}]},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "research.json"
            output_path = Path(tmp) / "aggregation.json"
            data_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
            with patch.object(aggregator, "DATA", data_path), patch.object(aggregator, "OUTPUT", output_path):
                self.assertEqual(aggregator.main(), 0)
            saved = __import__("json").loads(data_path.read_text(encoding="utf-8"))
            report = __import__("json").loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["player_history_aggregation"]["published_squad_players"], 3)
            self.assertEqual(len(report["players_incomplete"]), 3)


if __name__ == "__main__":
    unittest.main()
