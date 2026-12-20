import unittest
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import verify_official_board_xi as verifier

class OfficialBoardVerifierTests(unittest.TestCase):
    def test_accepts_https_approved_board_host(self):
        self.assertTrue(verifier.valid_official_url("https://www.icc-cricket.com/matches/example"))

    def test_rejects_third_party_and_http(self):
        self.assertFalse(verifier.valid_official_url("https://www.cricbuzz.com/scorecard"))
        self.assertFalse(verifier.valid_official_url("http://www.icc-cricket.com/matches/example"))

    def test_timestamp_requires_timezone_and_not_future(self):
        self.assertTrue(verifier.valid_timestamp("2026-12-20T10:00:00+05:30"))
        self.assertFalse(verifier.valid_timestamp("2026-12-20T10:00:00"))
        self.assertFalse(verifier.valid_timestamp("2999-01-01T00:00:00Z"))

    def test_name_normalization(self):
        self.assertEqual(verifier.norm("A. B-Campbell"), "abcampbell")

if __name__ == "__main__":
    unittest.main()
