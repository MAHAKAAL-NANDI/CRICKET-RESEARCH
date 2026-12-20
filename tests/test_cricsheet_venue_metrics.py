import unittest

from scripts.fetch_cricsheet_histories import calculate_venue_metrics

class CricsheetVenueMetricsTests(unittest.TestCase):
    def test_calculates_all_six_metrics_from_ten_sourced_matches(self):
        rows = []
        for i in range(10):
            if i % 2 == 0:
                teams = "Team A Men vs Team B Men"
                result = "Team B won by 5 wickets"
                score = "150/8 (20) vs 151/5 (18.4)"
            else:
                teams = "Team A Men vs Team B Men"
                result = "Team A won by 10 runs"
                score = "170/6 (20) vs 160/8 (20)"
            rows.append({
                "date": f"2026-12-{20-i:02d}",
                "teams": teams,
                "score": score,
                "result": result,
                "source": "https://cricsheet.org/fixtures/test.json",
            })
        metrics = calculate_venue_metrics(rows)
        self.assertEqual(metrics["sample_count"], 10)
        self.assertEqual(metrics["average_first_innings"], 160.0)
        self.assertEqual(metrics["average_second_innings"], 155.5)
        self.assertEqual(metrics["highest_innings_score"], 170)
        self.assertEqual(metrics["lowest_innings_score"], 150)
        self.assertEqual(metrics["highest_successful_chase"], 151)
        self.assertEqual(metrics["lowest_successful_defence"], 170)

    def test_refuses_partial_venue_samples(self):
        self.assertEqual(calculate_venue_metrics([]), {})

if __name__ == "__main__":
    unittest.main()
