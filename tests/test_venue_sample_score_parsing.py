import unittest

from scripts.calculate_venue_sample_stats import score_value

class VenueSampleScoreParsingTests(unittest.TestCase):
    def test_parses_runs_with_wickets_and_overs(self):
        self.assertEqual(score_value("168/7 (20.0)"), 168)
        self.assertEqual(score_value("163/10 (19.5)"), 163)
        self.assertEqual(score_value("150/8"), 150)

    def test_rejects_unparseable_score(self):
        self.assertIsNone(score_value("No score"))
        self.assertIsNone(score_value(""))

if __name__ == "__main__":
    unittest.main()
