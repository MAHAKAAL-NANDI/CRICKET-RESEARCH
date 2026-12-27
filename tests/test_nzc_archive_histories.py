import unittest

from scripts.fetch_nzc_archive_histories import (
    ArchiveParser, KNOWN_PLAYER_PROFILES, KNOWN_PLAYER_ARCHIVE_T20, build_name_index, parse_scorecard, resolve_player,
)


class NZCArchiveHistoryTests(unittest.TestCase):
    def setUp(self):
        self.players = [
            {"name": "Jacob Cumming", "recent_matches": []},
            {"name": "Zac Cumming", "recent_matches": []},
            {"name": "Matt Henry", "recent_matches": []},
            {"name": "Lachie Harper", "recent_matches": []},
        ]
        self.exact, self.initials, self.surnames = build_name_index(self.players)

    def test_known_profiles_cover_players_missing_from_alphabetical_index(self):
        for key in ("jarrodmckay", "thornparkes", "raunaqkapur", "rhysmariu", "gusmckenzie", "mattrowe", "willorourke", "lachieharper", "campaul"):
            self.assertTrue(KNOWN_PLAYER_PROFILES[key].startswith("https://archive.blackcaps.co.nz/Players/"))

    def test_official_archive_fallback_has_verified_career_totals_and_scorecards(self):
        expected = {
            "jacobcumming": 6, "zaccumming": 3, "jarrodmckay": 1,
            "thornparkes": 6, "lachieharper": 8, "raunaqkapur": 2,
            "rhysmariu": 9, "campaul": 8,
        }
        for player, total in expected.items():
            item = KNOWN_PLAYER_ARCHIVE_T20[player]
            self.assertEqual(item["appearances"], total)
            self.assertEqual(len(item["scorecards"]), total)
            self.assertTrue(item["match_list_url"].startswith("https://archive.blackcaps.co.nz/Players/"))

    def test_official_profiles_confirm_zero_t20_appearances_for_three_players(self):
        for player in ("tobyhart", "thomasoconnor", "mattrowe"):
            item = KNOWN_PLAYER_ARCHIVE_T20[player]
            self.assertEqual(item["appearances"], 0)
            self.assertIsNone(item["match_list_url"])
            self.assertEqual(item["scorecards"], [])

    def test_long_career_fallback_keeps_scorecard_scan_bounded(self):
        self.assertEqual(KNOWN_PLAYER_ARCHIVE_T20["gusmckenzie"]["appearances"], 26)
        self.assertGreaterEqual(len(KNOWN_PLAYER_ARCHIVE_T20["gusmckenzie"]["scorecards"]), 10)
        self.assertEqual(KNOWN_PLAYER_ARCHIVE_T20["willorourke"]["appearances"], 53)
        self.assertGreaterEqual(len(KNOWN_PLAYER_ARCHIVE_T20["willorourke"]["scorecards"]), 10)

    def test_initial_surname_aliases_are_unique_and_exact(self):
        self.assertIs(resolve_player("JM Cumming", self.exact, self.initials, self.surnames), self.players[0])
        self.assertIs(resolve_player("ZC Cumming", self.exact, self.initials, self.surnames), self.players[1])
        self.assertIs(resolve_player("M Henry", self.exact, self.initials, self.surnames), self.players[2])

    def test_ambiguous_initial_surname_is_rejected(self):
        players = [{"name": "Jacob Cumming"}, {"name": "John Cumming"}]
        exact, initials, surnames = build_name_index(players)
        self.assertIsNone(resolve_player("J Cumming", exact, initials, surnames))

    def test_unique_surname_resolves_bowler_only_rows(self):
        self.assertIs(resolve_player("Harper", self.exact, self.initials, self.surnames), self.players[3])

    def test_ci_source_uses_official_nzc_archive_mirror(self):
        from scripts.fetch_nzc_archive_histories import BASE
        self.assertEqual(BASE, "https://archive.blackcaps.co.nz")
        for item in KNOWN_PLAYER_ARCHIVE_T20.values():
            self.assertTrue(item["profile_url"].startswith(BASE + "/Players/"))
            for url in item["scorecards"]:
                if "cricketarchive.com" not in url:
                    self.assertTrue(url.startswith(BASE + "/Scorecards/"))

    def test_parser_discovers_scorecard_links(self):
        parser = ArchiveParser()
        parser.feed('<html><a href="/Scorecards/1415/1415428.html">Otago v Canterbury</a></html>')
        self.assertEqual(parser.links[0][0], "/Scorecards/1415/1415428.html")

    def test_completed_official_scorecard_extracts_batting_and_bowling(self):
        html = """
        <table>
          <tr><td>tt16255</td><td>nztt544</td><td>Otago v Canterbury</td></tr>
          <tr><td>Venue</td><td>Molyneux Park, Alexandra on 28th December 2025 (20-over match)</td></tr>
          <tr><td>Result</td><td>Canterbury won by 28 runs</td></tr>
          <tr><td>Canterbury innings</td></tr>
          <tr><td>CJ Bowes</td><td>b Lockrose</td><td>40</td><td>27</td><td>41</td><td>6</td><td>1</td><td>148.15</td></tr>
          <tr><td>Total</td><td>188</td></tr>
          <tr><td>Otago bowling</td></tr>
          <tr><td>MB Bacon</td><td>4</td><td>0</td><td>35</td><td>1</td></tr>
          <tr><td>Otago innings</td></tr>
          <tr><td>JM Cumming</td><td>not out</td><td>12</td><td>9</td><td>10</td><td>1</td><td>0</td><td>133.3</td></tr>
          <tr><td>Total</td><td>160</td></tr>
          <tr><td>Canterbury bowling</td></tr>
          <tr><td>Matt Henry</td><td>4</td><td>0</td><td>23</td><td>2</td></tr>
          <tr><td>Harper</td><td>4</td><td>1</td><td>17</td><td>4</td></tr>
        </table>
        """
        from unittest.mock import patch
        with patch("scripts.fetch_nzc_archive_histories.fetch", return_value=html):
            records = parse_scorecard(
                "https://archive.blackcaps.co.nz/Scorecards/1415/1415428.html",
                "2026-12-27", self.exact, self.initials, self.surnames,
            )
        by_player = {row["_player_key"]: row for row in records}
        self.assertEqual(by_player["jacobcumming"]["date"], "2025-12-28")
        self.assertEqual(by_player["jacobcumming"]["batting"]["runs"], 12)
        self.assertEqual(by_player["matthenry"]["bowling"]["wickets"], 2)
        self.assertEqual(by_player["lachieharper"]["bowling"]["wickets"], 4)

    def test_no_result_scorecard_is_rejected(self):
        html = """
        <table>
          <tr><td>Otago v Canterbury</td></tr>
          <tr><td>Venue</td><td>Molyneux Park on 28th December 2025 (20-over match)</td></tr>
          <tr><td>Result</td><td>No result</td></tr>
        </table>
        """
        from unittest.mock import patch
        with patch("scripts.fetch_nzc_archive_histories.fetch", return_value=html):
            records = parse_scorecard(
                "https://archive.blackcaps.co.nz/Scorecards/1415/1415428.html",
                "2026-12-27", self.exact, self.initials,
            )
        self.assertEqual(records, [])


if __name__ == "__main__":
    unittest.main()
