import unittest

from scripts.fetch_nzc_archive_player_histories import (
    discover_match_list_urls,
    parse_match_list_rows,
    parse_scorecard,
    profile_id_from_href,
    profile_heading_matches,
    canonical_archive_url,
)
from scripts.history_provenance import source_name_for_url
from scripts.fetch_google_player_histories import competition_search_terms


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

    def test_fixture_registers_exact_official_nzc_profiles_for_published_squad(self):
        import json
        from pathlib import Path

        fixture = json.loads(
            (Path(__file__).resolve().parents[1] / "data" / "fixture.json").read_text(encoding="utf-8")
        )
        profiles = fixture["target_match"]["nzc_archive_player_profiles"]
        self.assertEqual(len(profiles), 25)
        self.assertIn("Jess Kerr", profiles)
        for name, url in profiles.items():
            self.assertTrue(name.strip())
            self.assertEqual(
                __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(url).hostname,
                "archive.nzc.nz",
            )
            self.assertTrue(profile_id_from_href(url), name)

    def test_nzc_archive_urls_use_the_accessible_blackcaps_mirror(self):
        self.assertEqual(
            canonical_archive_url("https://archive.nzc.nz/Players/2328/2328883/2328883.html"),
            "https://archive.blackcaps.co.nz/Players/2328/2328883/2328883.html",
        )
        self.assertEqual(
            canonical_archive_url("https://archive.blackcaps.co.nz/Scorecards/1469/1469515.html"),
            "https://archive.blackcaps.co.nz/Scorecards/1469/1469515.html",
        )

    def test_profile_identity_requires_exact_heading_not_related_player_body_text(self):
        self.assertTrue(profile_heading_matches(
            "<html><h1>Rebecca Burns</h1><p>Related players: Rachel Bryant</p></html>",
            "Rebecca Burns",
        ))
        self.assertFalse(profile_heading_matches(
            "<html><h1>Rachel Bryant</h1><p>Related players: Rebecca Burns</p></html>",
            "Rebecca Burns",
        ))
        self.assertFalse(profile_heading_matches(
            "<html><p>Rebecca Burns appears in the page body only</p></html>",
            "Rebecca Burns",
        ))
        self.assertTrue(profile_heading_matches(
            "<html><h1>NZC Archive</h1><h2>Rebecca Burns</h2></html>",
            "Rebecca Burns",
        ))
        self.assertFalse(profile_heading_matches(
            "<html><h1>Rebecca Burns - related profiles</h1></html>",
            "Rebecca Burns",
        ))

    def test_official_archive_host_has_canonical_provenance(self):
        self.assertEqual(
            source_name_for_url("https://archive.nzc.nz/Scorecards/1415/1415471.html"),
            "New Zealand Cricket official archive scorecard",
        )
        self.assertEqual(
            source_name_for_url("https://archive.blackcaps.co.nz/Scorecards/1415/1415471.html"),
            "CricketArchive scorecard",
        )

    def test_profile_id_is_extracted_from_official_archive_path(self):
        self.assertEqual(
            profile_id_from_href("../Players/1198/1198977/1198977.html"),
            "1198977",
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
        self.assertEqual(record["source_name"], "CricketArchive scorecard")


    def test_fixture_registers_seven_additional_verified_nzc_profiles(self):
        import json
        from pathlib import Path

        profiles = json.loads(
            (Path(__file__).resolve().parents[1] / "data" / "fixture.json").read_text(encoding="utf-8")
        )["target_match"]["nzc_archive_player_profiles"]
        expected = {
            "Xara Jetly": "https://archive.nzc.nz/Players/2151/2151508/2151508.html",
            "Georgia Plimmer": "https://archive.nzc.nz/Players/2194/2194803/2194803.html",
            "Suzie Bates": "https://archive.nzc.nz/Players/45/45878/45878.html",
            "Eden Carson": "https://archive.nzc.nz/Players/1950/1950677/1950677.html",
            "Nicole Baird": "https://archive.nzc.nz/Players/2616/2616768/2616768.html",
            "Emma Black": "https://archive.nzc.nz/Players/1950/1950676/1950676.html",
            "Polly Inglis": "https://archive.nzc.nz/Players/1202/1202158/1202158.html",
        }
        for name, url in expected.items():
            with self.subTest(player=name):
                self.assertEqual(profiles[name], url)
                self.assertEqual(profile_id_from_href(url), url.rsplit("/", 1)[-1].removesuffix(".html"))

    def test_fixture_registers_verified_ellyse_and_melie_archive_profiles(self):
        import json
        from pathlib import Path

        target = json.loads(
            (Path(__file__).resolve().parents[1] / "data" / "fixture.json").read_text(encoding="utf-8")
        )["target_match"]
        profiles = target["nzc_archive_player_profiles"]
        self.assertEqual(
            profiles["Ellyse Perry"],
            "https://archive.nzc.nz/Players/187/187173/187173.html",
        )
        self.assertEqual(
            profiles["Melie Kerr"],
            "https://archive.nzc.nz/Players/1753/1753217/1753217.html",
        )
        self.assertEqual(target["nzc_archive_player_profile_names"]["Melie Kerr"], "Amelia Kerr")
        self.assertIn("cricketwellington", target["nzc_archive_player_profile_alias_sources"]["Melie Kerr"])
        self.assertTrue(profile_heading_matches("<h1>Amelia Kerr</h1>", "Amelia Kerr"))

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
