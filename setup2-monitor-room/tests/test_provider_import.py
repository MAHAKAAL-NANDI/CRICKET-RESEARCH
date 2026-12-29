import sys
import unittest
from pathlib import Path

SETUP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SETUP_DIR))
import providers


class ProviderImportTests(unittest.TestCase):
    def test_official_and_live_adapters_are_available(self):
        self.assertTrue(callable(providers.poll_official_sources))
        self.assertTrue(callable(providers.poll_cricbuzz))
        self.assertTrue(callable(providers.poll_sportmonks))


if __name__ == "__main__":
    unittest.main()
