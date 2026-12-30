import sys
import unittest
from pathlib import Path

SETUP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SETUP_DIR))
import providers


class ProviderImportTests(unittest.TestCase):
    def test_official_terminal_detection_recognizes_numeric_win_margin(self):
        match = providers.official_terminal_status(
            "Alpha won by 23 runs", ("Alpha", "Beta")
        )
        self.assertIsNotNone(match)
        self.assertEqual(match.group(0), "Alpha won by 23")
        self.assertIsNone(providers.official_terminal_status(
            "Alpha won by \\d runs", ("Alpha", "Beta")
        ))
        self.assertIsNotNone(providers.official_terminal_status(
            "Match completed", ("Alpha", "Beta")
        ))

    def test_official_and_live_adapters_are_available(self):
        self.assertTrue(callable(providers.poll_official_sources))
        self.assertTrue(callable(providers.poll_cricbuzz))
        self.assertTrue(callable(providers.poll_sportmonks))
        self.assertTrue(providers.official_source(
            "https://web.cricket-australia.pulselive.com/matches/CA%3A40735/scorecard"
        ))
        self.assertTrue(providers.mr.official_source_url(
            "https://web.cricket-australia.pulselive.com/matches/CA%3A40735/scorecard"
        ))


if __name__ == "__main__":
    unittest.main()
