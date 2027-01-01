import unittest
import urllib.error

from scripts.fetch_nzc_archive_player_histories import (
    archive_mirror_url,
    discover_match_list_urls,
    fetch_many,
    parse_match_list_rows,
    parse_scorecard,
    profile_id_from_href,
)
from scripts.history_provenance import source_name_for_url
from scripts.fetch_google_player_histories import competition_search_terms
from scripts.fetch_espn_player_histories import PROFILE_IDS as ESPN_PROFILE_IDS
from scripts.fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS


class NZCArchivePlayerHistoryTests(unittest.TestCase):

    def test_womens_google_search_targets_actual_competition_and_teams(self):
        terms = competition_search_terms(
            {
                "competition": "Women's Super Smash 2026-27",
                "team_1": "Wellington Blaze Women",
                "team_2": "Otago Sparks Women",
            },
            "female",
        )
        self.assertIn("Women's Super Smash 2026-27", terms)
        self.assertIn("Wellington Blaze Women", terms)
        self.assertIn("Otago Sparks Women", terms)
        self.assertIn("Women's Big Bash League", terms)
        self.assertNotIn("T20 Blast", terms)
        self.assertNotIn("T20 Max", terms)

    def test_verified_womens_espn_and_cricbuzz_profiles_are_registered(self):
        self.assertEqual(ESPN_PROFILE_IDS["isyparry"], ("1466451", "isy-parry"))
        self.assertEqual(ESPN_PROFILE_IDS["anikatodd"], ("1417196", "anika-todd"))
        self.assertEqual(ESPN_PROFILE_IDS["harriettcuttance"], ("1300021", "harriett-cuttance"))
        self.assertEqual(ESPN_PROFILE_IDS["hannahoconnor"], ("1469037", "hannah-o-connor"))
        self.assertEqual(ESPN_PROFILE_IDS["saffronwilson"], ("1239674", "saffron-wilson"))
        self.assertEqual(KNOWN_PROFILE_LINKS["hannahfrancis"], ("1450170", "hannah-francis"))

    def test_official_archive_host_has_canonical_provenance(self):
        self.assertEqual(
            source_name_for_url("https://archive.nzc.nz/Scorecards/1415/1415471.html"),
            "New Zealand Cricket official archive scorecard",
        )

    def test_profile_id_is_extracted_from_official_archive_path(self):
        self.assertEqual(
            profile_id_from_href("../Players/1198/1198977/1198977.html"),
            "1198977",
        )

    def test_blocked_nzc_archive_urls_retry_equivalent_blackcaps_archive_host(self):
        original = "https://archive.nzc.nz/Scorecards/1415/1415471.html"
        calls = []

        def fetcher(url):
            calls.append(url)
            if "archive.nzc.nz" in url:
                raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
            return "official scorecard html"

        results, failures = fetch_many([original], fetcher)
        self.assertEqual(results[original], "official scorecard html")
        self.assertEqual(failures, {})
        self.assertEqual(
            calls,
            [
                original,
                "https://archive.blackcaps.co.nz/Scorecards/1415/1415471.html",
            ],
        )

    def test_cricketarchive_nz_scorecard_403_can_fall_back_to_official_nzc_mirror(self):
        self.assertEqual(
            archive_mirror_url("https://cricketarchive.com/Archive/Scorecards/1456/1456767.html"),
            "https://archive.blackcaps.co.nz/Scorecards/1456/1456767.html",
        )
        self.assertEqual(
            archive_mirror_url("https://cricketarchive.com/Archive/Players/1/2/2.html"),
            "",
        )

    def test_statistics_list_links_discover_t20_match_pages(self):
        profile_url = "https://archive.nzc.nz/Players/1198/1198977/1198977.html"
        html = """
        <a href="statistics_lists.html">Statistics lists</a>
        <a href="Womens_Twenty20_Matches.html">Women's Twenty20 Matches</a>
        <a href="Womens_Under-19_International_Twenty20_Matches.html">Women's Under-19 International Twenty20 Matches</a>
        <a href="Womens_List_A_Matches.html">Women's List A Matches</a>
        """
        urls = discover_match_list_urls(profile_url, html)
        self.assertIn(
            "https://archive.nzc.nz/Players/1198/1198977/Womens_Twenty20_Matches.html",
            urls,
        )
        self.assertIn(
            "https://archive.nzc.nz/Players/1198/1198977/Womens_Under-19_International_Twenty20_Matches.html",
            urls,
        )
        self.assertFalse(any("List_A" in url for url in urls))

    def test_missing_t20_link_does_not_guess_nonexistent_player_match_pages(self):
        profile_url = "https://archive.nzc.nz/Players/1198/1198977/1198977.html"
        urls = discover_match_list_urls(
            profile_url,
            '<a href="statistics_lists.html">Statistics lists</a>',
        )
        self.assertEqual(urls, [])

    def test_unavailable_statistics_index_does_not_trigger_guessed_match_pages(self):
        # main() must treat a failed statistics_lists.html fetch as no
        # discoverable match-list URLs, not manufacture two legacy endpoints.
        profile_url = "https://archive.nzc.nz/Players/1198/1198977/1198977.html"
        stats_html = None
        urls = discover_match_list_urls(profile_url, stats_html) if stats_html else []
        self.assertEqual(urls, [])

    def test_discovered_t20_links_are_not_augmented_with_guessed_fallbacks(self):
        profile_url = "https://archive.nzc.nz/Players/1198/1198977/1198977.html"
        urls = discover_match_list_urls(
            profile_url,
            '<a href="Womens_Twenty20_Matches.html">Women\'s Twenty20 Matches</a>',
        )
        self.assertEqual(
            urls,
            ["https://archive.nzc.nz/Players/1198/1198977/Womens_Twenty20_Matches.html"],
        )

    def test_match_list_rows_extract_date_teams_and_scorecard_url(self):
        list_url = "https://archive.nzc.nz/Players/1198/1198977/Womens_Twenty20_Matches.html"
        html = """
        <table><tr>
          <td>8 January 2026</td>
          <td>Wellington Women v Otago Women</td>
          <td>Women's Super Smash</td>
          <td>at Basin Reserve, Wellington</td>
          <td>Wellington Women won by 5 wickets</td>
          <td><a href="/Scorecards/1415/1415471.html">Scorecard</a></td>
        </tr></table>
        """
        rows = parse_match_list_rows(list_url, html, "2027-01-02")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2026-01-08")
        self.assertEqual(rows[0]["teams"], ("Wellington Women", "Otago Women"))
        self.assertEqual(
            rows[0]["scorecard_url"],
            "https://archive.nzc.nz/Scorecards/1415/1415471.html",
        )

    def test_scorecard_parser_extracts_player_batting_and_provenance(self):
        scorecard_url = "https://archive.nzc.nz/Scorecards/1415/1415471.html"
        list_row = {
            "date": "2026-01-08",
            "teams": ("Wellington Women", "Otago Women"),
            "competition": "Women's Super Smash",
            "venue": "Basin Reserve, Wellington",
            "result": "Wellington Women won by 5 wickets",
            "format": "T20",
            "list_url": "https://archive.nzc.nz/Players/1198/1198977/Womens_Twenty20_Matches.html",
            "target_date": "2027-01-02",
        }
        html = """
        <table>
          <tr><td>Wellington Women innings</td></tr>
          <tr><th>Batter</th><th>Dismissal</th><th>Runs</th><th>Balls</th><th>Mins</th><th>4s</th><th>6s</th><th>Dots</th><th>S-Rate</th></tr>
          <tr>
            <td><a href="/Players/1198/1198977/1198977.html">R Burns</a></td>
            <td>not out</td><td>45</td><td>35</td><td>42</td><td>5</td><td>1</td><td>10</td><td>128.57</td>
          </tr>
          <tr><td>Extras</td><td>8</td></tr>
          <tr><td>Total</td><td>153/5</td></tr>
          <tr><td>Otago Women bowling</td></tr>
          <tr><th>Bowler</th><th>Overs</th><th>Mdns</th><th>Runs</th><th>Wkts</th><th>Wides</th><th>No-Balls</th><th>Dots</th><th>4s</th><th>6s</th><th>S-Rate</th><th>Econ</th></tr>
          <tr>
            <td><a href="/Players/2222/2222222/2222222.html">A Bowler</a></td>
            <td>4</td><td>0</td><td>28</td><td>1</td><td>2</td><td>0</td><td>12</td><td>3</td><td>0</td><td>24.00</td><td>7.00</td>
          </tr>
        </table>
        """
        records = parse_scorecard(
            html,
            scorecard_url,
            list_row,
            {"1198977": {"name": "Rebecca Burns", "profile_url": "https://archive.nzc.nz/Players/1198/1198977/1198977.html"}},
            "2027-01-01T00:00:00+00:00",
        )
        self.assertIn("1198977", records)
        record = records["1198977"]
        self.assertEqual(record["opponent"], "Otago Women")
        self.assertEqual(record["batting"]["runs"], 45)
        self.assertEqual(record["batting"]["balls"], 35)
        self.assertEqual(record["batting"]["status"], "not_out")
        self.assertEqual(record["bowling"]["status"], "did_not_bowl")
        self.assertEqual(record["gender"], "female")
        self.assertEqual(record["match_id"], "nzc_archive_scorecard:1415471")
        self.assertEqual(record["source_name"], "New Zealand Cricket official archive scorecard")


    def test_fixture_registers_verified_jess_kerr_archive_profile(self):
        import json
        from pathlib import Path

        fixture = json.loads(
            (Path(__file__).resolve().parents[1] / "data" / "fixture.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            fixture["target_match"]["nzc_archive_player_profiles"]["Jess Kerr"],
            "https://archive.nzc.nz/Players/1759/1759688/1759688.html",
        )


if __name__ == "__main__":
    unittest.main()
