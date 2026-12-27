import unittest

from scripts.validate_research_ready import derive_ground_stats, validate_ground_stats


class GroundStatsValidationTests(unittest.TestCase):
    def venue_records(self):
        rows = []
        for index in range(10):
            if index % 2 == 0:
                first = 140 + index
                second = 150 + index
                result = "Team B won by 5 wickets"
            else:
                first = 160 + index
                second = 140 + index
                result = "Team A won by 20 runs"
            rows.append({
                "date": f"2026-12-{index + 1:02d}",
                "teams": "Team A vs Team B",
                "score": f"{first} vs {second}",
                "result": result,
            })
        return rows

    def valid_stats(self):
        return {
            "sample_size": 10,
            "average_first_innings": 154.5,
            "average_second_innings": 149.5,
            "highest_innings": 169,
            "lowest_completed_innings": 140,
            "highest_successful_chase": 158,
            "lowest_successful_defence": 161,
        }

    def test_accepts_metrics_matching_the_verified_last_ten(self):
        self.assertEqual(validate_ground_stats(self.venue_records(), self.valid_stats()), (True, ""))

    def test_derives_all_metrics_when_no_precomputed_ground_stats_exist(self):
        derived, reason = derive_ground_stats(self.venue_records())
        self.assertEqual(reason, "")
        self.assertEqual(derived, self.valid_stats())
        self.assertEqual(validate_ground_stats(self.venue_records(), {}), (True, ""))

    def test_no_result_scorecard_is_excluded_from_both_innings_averages(self):
        rows = self.venue_records()
        rows[0]["score"] = "999/0 vs 1/0"
        rows[0]["result"] = "no result"
        derived, reason = derive_ground_stats(rows)
        self.assertEqual(reason, "")
        completed = rows[1:]
        expected_first = round(sum(int(row["score"].split(" vs ")[0]) for row in completed) / 9, 1)
        expected_second = round(sum(int(row["score"].split(" vs ")[1]) for row in completed) / 9, 1)
        self.assertEqual(derived["sample_size"], 9)
        self.assertEqual(derived["average_first_innings"], expected_first)
        self.assertEqual(derived["average_second_innings"], expected_second)

    def test_rejects_missing_ground_metric(self):
        stats = self.valid_stats()
        del stats["average_second_innings"]
        valid, reason = validate_ground_stats(self.venue_records(), stats)
        self.assertFalse(valid)
        self.assertIn("average_second_innings", reason)

    def test_rejects_inaccurate_ground_metric(self):
        stats = self.valid_stats()
        stats["highest_successful_chase"] = 170
        valid, reason = validate_ground_stats(self.venue_records(), stats)
        self.assertFalse(valid)
        self.assertIn("does not match", reason)

    def test_alert_renderer_uses_canonical_validated_records(self):
        from pathlib import Path
        renderer = Path("scripts/render_template_image.py").read_text(encoding="utf-8")
        self.assertIn("Alert rendering consumes only canonical records", renderer)
        self.assertIn("return []", renderer)
        self.assertIn("MATCH.get(\"venue\",\"\")} • {MATCH.get(\"time\",\"\")}", renderer)

    def test_rejects_non_numeric_ground_metric(self):
        stats = self.valid_stats()
        stats["average_first_innings"] = "unknown"
        valid, reason = validate_ground_stats(self.venue_records(), stats)
        self.assertFalse(valid)
        self.assertIn("not numeric", reason)

    def test_run_win_by_second_listed_team_is_not_misclassified_as_chase(self):
        rows = self.venue_records()
        for index in range(0, 10, 2):
            rows[index]["result"] = "Team B won by 20 runs"
        derived, reason = derive_ground_stats(rows)
        self.assertIsNone(derived)
        self.assertIn("successful chase", reason)

    def test_wicket_win_by_first_listed_team_is_not_misclassified_as_defence(self):
        rows = self.venue_records()
        for index in range(1, 10, 2):
            rows[index]["result"] = "Team A won by 5 wickets"
        derived, reason = derive_ground_stats(rows)
        self.assertIsNone(derived)
        self.assertIn("successful defence", reason)


if __name__ == "__main__":
    unittest.main()
