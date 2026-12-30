import unittest

from scripts.validate_research_ready import secure_source


class SecureSourceValidationTests(unittest.TestCase):
    def test_accepts_absolute_https_url_with_host(self):
        self.assertTrue(secure_source({"source_url": "https://www.icc-cricket.com/matches/123"}))

    def test_rejects_scheme_only_https_string(self):
        self.assertFalse(secure_source({"source_url": "https://"}))

    def test_rejects_https_without_hostname(self):
        self.assertFalse(secure_source({"source_url": "https:///path"}))

    def test_rejects_embedded_credentials(self):
        self.assertFalse(secure_source({"source_url": "https://user:pass@example.com/scorecard"}))

    def test_rejects_whitespace_in_url(self):
        self.assertFalse(secure_source({"source_url": "https://example.com/score card"}))

    def test_rejects_non_https_and_empty_values(self):
        for value in ("http://example.com", "", None, 17):
            with self.subTest(value=value):
                self.assertFalse(secure_source({"source_url": value}))


if __name__ == "__main__":
    unittest.main()
