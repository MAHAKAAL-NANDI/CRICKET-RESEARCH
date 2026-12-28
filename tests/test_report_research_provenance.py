"""Regression tests for source provenance required by readiness checks."""
import unittest
from scripts.validate_research_ready import secure_source


class ResearchProvenanceTests(unittest.TestCase):
    def test_requires_https_source_for_panel_record(self):
        self.assertTrue(secure_source({"source": "https://www.google.com/search?q=match+scorecard"}))\n        self.assertFalse(secure_source({"source": "https://example.org/match/1"}))
        self.assertFalse(secure_source({"source": "http://example.org/match/1"}))
        self.assertFalse(secure_source({"source": "example.org/match/1"}))
        self.assertFalse(secure_source({"source": ""}))
        self.assertFalse(secure_source({}))


if __name__ == "__main__":
    unittest.main()
