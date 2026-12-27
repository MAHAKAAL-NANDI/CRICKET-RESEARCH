import unittest
from scripts.fetch_espncricinfo_statsguru_direct import GooglePlayerSearchParser


class GooglePlayerDiscoveryTests(unittest.TestCase):
    def test_extracts_exact_espn_profile_from_google_redirect(self):
        parser = GooglePlayerSearchParser()
        parser.feed('<a href="/url?q=https%3A%2F%2Fstats.espncricinfo.com%2Fci%2Fengine%2Fplayer%2F12345.html&sa=U">Shreyas Iyer profile</a>')
        self.assertEqual(parser.anchors, [{"id": "12345", "name": "Shreyas Iyer profile"}])

    def test_rejects_non_espn_host_even_when_path_looks_valid(self):
        parser = GooglePlayerSearchParser()
        parser.feed('<a href="https://evil.example/ci/engine/player/12345.html">Shreyas Iyer</a>')
        self.assertEqual(parser.anchors, [])

    def test_rejects_direct_untrusted_player_url(self):
        parser = GooglePlayerSearchParser()
        parser.feed('<a href="http://stats.espncricinfo.com/ci/engine/player/12345.html">Shreyas Iyer</a>')
        self.assertEqual(parser.anchors, [])


if __name__ == "__main__":
    unittest.main()
