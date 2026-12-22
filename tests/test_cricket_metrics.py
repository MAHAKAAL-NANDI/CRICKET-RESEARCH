import unittest
from scripts.cricket_metrics import overs_to_legal_balls


class CricketMetricsTests(unittest.TestCase):
    def test_overs_notation_converts_to_legal_balls(self):
        self.assertEqual(overs_to_legal_balls("0.0"), 0)
        self.assertEqual(overs_to_legal_balls("1.0"), 6)
        self.assertEqual(overs_to_legal_balls("3.4"), 22)
        self.assertEqual(overs_to_legal_balls("19.5"), 119)

    def test_invalid_overs_notation_returns_zero(self):
        self.assertEqual(overs_to_legal_balls("3.7"), 0)
        self.assertEqual(overs_to_legal_balls("-1.2"), 0)
        self.assertEqual(overs_to_legal_balls("abc"), 0)
        self.assertEqual(overs_to_legal_balls(None), 0)


if __name__ == "__main__":
    unittest.main()
