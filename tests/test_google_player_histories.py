import unittest
import json
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path

from scripts.fetch_google_player_histories import (
    GooglePlayerProfileParser, ProfileIdentityParser, resolve_google_profile,
    collect_player_history, GoogleCricbuzzPerformanceParser,
    cricbuzz_scorecard_record, google_cricbuzz_match_candidates,
    collect_google_cricbuzz_scorecards, verified_t20_history_count,
    merge_known_scorecard_candidates, merge_history_records, collection_failure_reason,
    google_search_fetch, main as google_main,
)
from scripts.history_verification import build_verification, verify_record


def parsed_espn_scorecard(match_id="98765", gender="male", fmt="T20"):
    teams = ["Team A", "Team B"]
    if gender == "female":
        teams = ["South Africa Women", "India Women"]
    return {
        "match_id": match_id, "format": fmt, "gender": gender,
        "match_date": "2026-12-10", "venue_name": "Ground",
        "result": teams[0] + " won by 10 runs", "dls_applied": False,
        "innings": [
            {
                "team": teams[0],
                "batters": [{"name": "Sample Player", "runs": 34, "balls": 20,
                             "fours": 3, "sixes": 1, "dismissal": "caught"}],
                "bowlers": [{"name": "Other Bowler", "overs": "4.0",
                             "runs_conceded": 25, "wickets": 1}],
            },
            {
                "team": teams[1],
                "batters": [{"name": "Other Batter", "runs": 20, "balls": 15,
                             "fours": 2, "sixes": 0}],
                "bowlers": [{"name": "Sample Player", "overs": "4.0",
                             "runs_conceded": 20, "wickets": 1}],
            },
        ],
    }


class GooglePlayerHistoryDiscoveryTests(unittest.TestCase):
    def test_main_checks_each_players_verified_history_using_its_own_name(self):
        records = []
        for index in range(1, 11):
            row = {
                "date": f"2026-12-{index:02d}",
                "match_date": f"2026-12-{index:02d}",
                "opponent": f"Opponent {index}",
                "format": "T20",
                "gender": "male",
                "match_id": f"cricbuzz_scorecard:{index}",
                "source": f"https://www.cricbuzz.com/api/mcenter/scorecard/{index}",
                "source_url": f"https://www.cricbuzz.com/api/mcenter/scorecard/{index}",
                "source_name": "Cricbuzz scorecard",
                "fetched_at": "2026-12-29T10:00:00+00:00",
                "batting": {"runs": index},
                "bowling": {"status": "did_not_bowl"},
            }
            row["verification"] = build_verification(
                "cricbuzz", row["source"], f'{{"scorecard":{index}}}'.encode(),
                row["fetched_at"], row, "Ready Player",
            )
            records.append(row)
        data = {
            "target_match": {
                "team_1": "Team A", "team_2": "Team B",
                "date": "2026-12-30", "format": "T20", "gender": "male",
            },
            "teams": [{"name": "Team A", "players": [{
                "name": "Ready Player", "history_status": "partial_verified_history",
                "recent_matches": records,
            }]}],
        }
        with TemporaryDirectory() as folder:
            path = Path(folder) / "research.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch("scripts.fetch_google_player_histories.DATA", path):
                self.assertEqual(google_main(), 0)
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["google_player_history_failures"], {})
        self.assertEqual(saved["teams"][0]["players"][0]["history_verified_records"], 10)

    def test_google_block_falls_back_to_verified_cricbuzz_profile_match_history(self):
        from scripts.fetch_google_player_histories import cricbuzz_profile_scorecard_candidates
        profile_rows = [{
            "date": "2026-12-30", "opponent": "Sydney Thunder", "format": "T20",
            "scorecard_url": "https://www.cricbuzz.com/live-cricket-scorecard/167550/syt-vs-prs-17th-match",
        }]
        with patch(
            "scripts.fetch_cricbuzz_player_histories.make_profile_records",
            return_value=profile_rows,
        ):
            candidates = cricbuzz_profile_scorecard_candidates(
                "Aneurin Donald", "2027-01-02", "male",
            )
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["match_id"], "167550")
        self.assertEqual(candidates[0]["player_id"], "10026")
        self.assertEqual(candidates[0]["discovery_source"], "Cricbuzz verified player profile match history")

    def test_verified_cricbuzz_profiles_cover_all_current_missing_squad_identities(self):
        from scripts.fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS
        self.assertEqual(KNOWN_PROFILE_LINKS["aneurindonald"][0], "10026")
        self.assertEqual(KNOWN_PROFILE_LINKS["trentboult"][0], "8117")

    def test_google_429_uses_bounded_retry_after_then_recovers(self):
        calls = []
        waits = []

        class RateLimited(Exception):
            code = 429
            headers = {"Retry-After": "3"}

        def fetcher(_url):
            calls.append(_url)
            if len(calls) == 1:
                raise RateLimited("rate limited")
            return "<html>recovered</html>"

        result = google_search_fetch(
            "https://www.google.com/search?q=player",
            fetcher=fetcher,
            sleep=waits.append,
            max_attempts=3,
        )
        self.assertEqual(result, "<html>recovered</html>")
        self.assertEqual(len(calls), 2)
        self.assertEqual(waits, [3])

    def test_google_429_stops_after_bounded_attempts(self):
        calls = []
        waits = []

        class RateLimited(Exception):
            code = 429

        def fetcher(_url):
            calls.append(_url)
            raise RateLimited("rate limited")

        with self.assertRaises(RateLimited):
            google_search_fetch(
                "https://www.google.com/search?q=player",
                fetcher=fetcher,
                sleep=waits.append,
                max_attempts=3,
            )
        self.assertEqual(len(calls), 3)
        self.assertEqual(waits, [2, 4])

    def test_source_failure_does_not_block_when_verified_history_is_complete(self):
        reason = collection_failure_reason(10, ["ESPNcricinfo: HTTP 403"], "complete_last_10")
        self.assertIsNone(reason)

    def test_source_failure_blocks_when_verified_history_remains_incomplete(self):
        reason = collection_failure_reason(6, ["ESPNcricinfo: HTTP 403"], "partial_verified_history")
        self.assertEqual(reason, "ESPNcricinfo: HTTP 403")

    def test_low_record_count_without_source_error_remains_a_readiness_failure(self):
        reason = collection_failure_reason(8, [], "partial_verified_history")
        self.assertEqual(reason, "Only 8/10 verified T20-family records after Cricbuzz and ESPN Google searches.")


    def test_short_career_is_ready_only_with_explicit_complete_audit(self):
        self.assertIsNone(collection_failure_reason(6, [], "complete_career_under_10", True))

    def test_short_career_status_without_complete_audit_remains_blocked(self):
        reason = collection_failure_reason(6, [], "complete_career_under_10", False)
        self.assertEqual(reason, "Only 6/10 verified T20-family records after Cricbuzz and ESPN Google searches.")

    def test_short_career_with_source_error_and_invalid_audit_remains_blocked(self):
        reason = collection_failure_reason(6, ["ESPNcricinfo: HTTP 403"], "complete_career_under_10", False)
        self.assertEqual(reason, "ESPNcricinfo: HTTP 403")

    def test_direct_script_bootstraps_repository_root_before_package_import(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" /
                  "fetch_google_player_histories.py").read_text(encoding="utf-8")
        self.assertLess(source.index("sys.path.insert(0, str(ROOT))"),
                        source.index("from scripts.fetch_espn_player_histories import"))

    def test_extracts_espn_profile_id_from_google_redirect(self):
        parser = GooglePlayerProfileParser()
        parser.feed(
            '<a href="/url?q=https%3A%2F%2Fwww.espncricinfo.com%2Fcricketers%2Fsample-player-12345">'
            'Sample Player profile</a>'
        )
        self.assertEqual(len(parser.profiles), 1)
        self.assertEqual(parser.profiles[0]["player_id"], "12345")
        self.assertEqual(parser.profiles[0]["slug"], "sample-player")

    def test_profile_identity_is_checked_against_fetched_page(self):
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">'
            'Sample Player profile</a>'
        )
        def searcher(_url):
            return google_html
        def fetcher(url):
            self.assertIn("sample-player-12345", url)
            return '<html><head><title>Sample Player Profile - ESPNcricinfo</title></head></html>'
        profile = resolve_google_profile("Sample Player", searcher=searcher, fetcher=fetcher)
        self.assertEqual(profile["player_id"], "12345")

    def test_verified_registry_profile_is_used_when_google_returns_no_links(self):
        # These squad players have independently reviewed profile IDs in the
        # shared ESPN registry; Google link parsing must not be the only route.
        for name, profile_slug in (
            ("Albert Esterhuysen", "albert-esterhuysen-1499151"),
            ("Will Malajczuk", "will-malajczuk-1503855"),
            ("Hugo Burdon", "hugo-burdon-1292752"),
            ("Aidan O'Connor", "aidan-o-connor-1415033"),
        ):
            def fetcher(url, expected=profile_slug, player=name):
                self.assertIn(expected, url)
                return f'<html><head><title>{player} Profile - ESPNcricinfo</title></head></html>'
            profile = resolve_google_profile(
                name, searcher=lambda _url: '<html><body>No profile links</body></html>',
                fetcher=fetcher,
            )
            self.assertEqual(profile["player_id"], profile_slug.rsplit("-", 1)[-1])
            self.assertTrue(profile.get("registry_fallback"))

    def test_unrelated_google_profile_results_trigger_verified_registry_fallback(self):
        name = "Albert Esterhuysen"
        slug = "albert-esterhuysen-1499151"
        fetched = []

        def fetcher(url):
            fetched.append(url)
            if slug in url:
                return f'<title>{name} Profile - ESPNcricinfo</title>'
            return '<title>Another Player Profile - ESPNcricinfo</title>'

        unrelated_google = (
            '<a href="https://www.espncricinfo.com/cricketers/another-player-12345">'
            'Another Player profile</a>'
        )
        profile = resolve_google_profile(
            name, searcher=lambda _url: unrelated_google, fetcher=fetcher,
        )
        self.assertTrue(profile.get("registry_fallback"))
        self.assertEqual(profile["player_id"], slug.rsplit("-", 1)[-1])
        self.assertTrue(any(slug in url for url in fetched))

    def test_google_redirects_and_protocol_relative_result_links_are_normalized(self):
        profile_parser = GooglePlayerProfileParser()
        profile_parser.feed(
            '<a href="https://www.google.com/url?url=http%3A%2F%2Fwww.espncricinfo.com%2Fcricketers%2Fsample-player-12345">Sample Player</a>'
        )
        self.assertEqual(len(profile_parser.profiles), 1)
        self.assertEqual(
            profile_parser.profiles[0]["url"],
            "https://www.espncricinfo.com/cricketers/sample-player-12345",
        )

        performance_parser = GoogleCricbuzzPerformanceParser()
        performance_parser.feed(
            '<a href="/url?q=https%3A%2F%2Fwww.cricbuzz.com%2Fplayer-match-performance%2Fmatch%2F159243%2Fplayer%2F18415%2Fbatting">Cricbuzz</a>'
            '<a href="//www.cricbuzz.com/player-match-performance/match/159244/player/18415/bowling">Cricbuzz</a>'
        )
        self.assertEqual(
            [row["match_id"] for row in performance_parser.matches],
            ["159243", "159244"],
        )

    def test_google_profile_discovery_repeats_distinct_queries_and_deduplicates(self):
        calls = []
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">'
            'Sample Player</a>'
        )
        def searcher(url):
            calls.append(url)
            return google_html
        from urllib.parse import parse_qs, urlsplit
        from scripts.fetch_google_player_histories import google_profile_candidates
        candidates = google_profile_candidates("Sample Player", searcher=searcher)
        queries = [parse_qs(urlsplit(url).query)["q"][0] for url in calls]
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(set(queries)), 3)
        self.assertEqual([item["player_id"] for item in candidates], ["12345"])

    def test_rejects_ambiguous_google_profile_candidates(self):
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-67890">Sample Player</a>'
        )
        with self.assertRaises(RuntimeError):
            resolve_google_profile(
                "Sample Player",
                searcher=lambda _url: google_html,
                fetcher=lambda _url: '<title>Sample Player Profile - ESPNcricinfo</title>',
            )

    def test_google_discovered_history_requires_real_scorecard_id(self):
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        )
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        matches_html = '''
        <table>
          <tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>
          <tr>
            <td><a href="https://www.espncricinfo.com/series/example/team-a-vs-team-b-98765/full-scorecard">Team A vs Team B</a></td>
            <td>34</td><td>1/20</td><td>10-Dec-2026</td><td>Ground</td><td>T20</td>
          </tr>
        </table>
        '''
        def fetcher(url):
            if url.endswith("/matches"):
                return matches_html
            if "/full-scorecard" in url:
                return "<html><title>Sample Player scorecard</title>Sample Player</html>"
            return profile_html
        player = {"name": "Sample Player", "recent_matches": []}
        with patch(
            "scripts.fetch_google_player_histories.parse_espncricinfo_scorecard",
            return_value=parsed_espn_scorecard(),
        ):
            count = collect_player_history(
                player, "2026-12-28",
                searcher=lambda _url: google_html,
                fetcher=fetcher,
            )
        self.assertEqual(count, 1)
        self.assertEqual(player["recent_matches"][0]["match_id"], "espn_scorecard:98765")
        self.assertTrue(player["recent_matches"][0]["source"].startswith("https://"))
        self.assertEqual(player["history_verified_records"], 1)
        self.assertTrue(verify_record(player["recent_matches"][0], "Sample Player")[0])
        self.assertEqual(player["recent_matches"][0]["batting"]["runs"], 34)
        self.assertEqual(player["recent_matches"][0]["bowling"]["wickets"], 1)


    def test_google_discovered_womens_history_is_tagged_female(self):
        google_html = '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        matches_html = """
        <table><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>
        <tr><td><a href="https://www.espncricinfo.com/series/example/south-africa-w-vs-india-w-98766/full-scorecard">SA W vs IND W</a></td>
        <td>34</td><td>1/20</td><td>10-Dec-2026</td><td>Ground</td><td>T20I</td></tr></table>
        """
        def fetcher(url):
            if url.endswith("/matches"):
                return matches_html
            if "/full-scorecard" in url:
                return "<html><title>Sample Player scorecard</title>Sample Player</html>"
            return profile_html
        player = {"name": "Sample Player", "recent_matches": []}
        with patch(
            "scripts.fetch_google_player_histories.parse_espncricinfo_scorecard",
            return_value=parsed_espn_scorecard("98766", "female", "T20I"),
        ):
            collect_player_history(player, "2026-12-28", target_gender="female",
                searcher=lambda _url: google_html, fetcher=fetcher)
        self.assertEqual(player["recent_matches"][0]["gender"], "female")


class GoogleCricbuzzScorecardTests(unittest.TestCase):
    def scorecard(self, **overrides):
        payload = {
            "matchHeader": {
                "matchId": 159243,
                "matchFormat": "T20",
                "complete": True,
                "state": "Complete",
                "matchStartTimestamp": 1784396700000,
                "seriesName": "T20 Blast 2026",
                "team1": {"name": "Northamptonshire"},
                "team2": {"name": "Hampshire"},
                "venue": {"name": "Edgbaston", "city": "Birmingham", "timezone": "+01:00"},
            },
            "status": "Northamptonshire won by 14 runs",
            "scoreCard": [
                {
                    "batTeamDetails": {
                        "batTeamName": "Northamptonshire",
                        "batsmenData": {
                            "bat_1": {
                                "batId": 18415, "batName": "Calvin Harrison",
                                "runs": 1, "balls": 2, "fours": 0, "sixes": 0,
                                "strikeRate": 50.0, "outDesc": "lbw b Sonny Baker",
                            }
                        },
                    },
                    "bowlTeamDetails": {"bowlTeamName": "Hampshire", "bowlersData": {}},
                },
                {
                    "batTeamDetails": {"batTeamName": "Hampshire", "batsmenData": {}},
                    "bowlTeamDetails": {
                        "bowlTeamName": "Northamptonshire",
                        "bowlersData": {
                            "bowl_1": {
                                "bowlerId": 18415, "bowlName": "Calvin Harrison",
                                "overs": 4, "maidens": 0, "runs": 32,
                                "wickets": 1, "economy": 8.0,
                            }
                        },
                    },
                },
            ],
        }
        payload["matchHeader"].update(overrides)
        return payload

    def test_google_parser_extracts_real_cricbuzz_match_and_player_ids(self):
        html = '''
        <a href="https://www.cricbuzz.com/player-match-performance/match/159243/player/18415/batting">Calvin Harrison</a>
        <a href="/url?q=https%3A%2F%2Fwww.cricbuzz.com%2Fplayer-match-performance%2Fmatch%2F159244%2Fplayer%2F18415%2Fbowling&sa=U">Calvin Harrison</a>
        <a href="https://example.com/player-match-performance/match/999/player/18415/batting">wrong host</a>
        <a href="https://www.cricbuzz.com/cricket-match-facts/159245/sample-t20-match">scorecard family</a>
        <a href="https://www.cricbuzz.com/live-cricket-scores/159246/sample-t20-match">live scores family</a>
        '''
        parser = GoogleCricbuzzPerformanceParser()
        parser.feed(html)
        self.assertEqual({(x["match_id"], x["player_id"]) for x in parser.matches},
                         {("159243", "18415"), ("159244", "18415"), ("159245", None), ("159246", None)})

    def test_verified_calvin_fallback_ids_are_used_when_google_returns_no_candidates(self):
        candidates = merge_known_scorecard_candidates("Calvin Harrison", [], "2027-01-02")
        self.assertEqual(len(candidates), 17)
        self.assertEqual(
            [row["match_id"] for row in candidates],
            ["176470", "176481", "176485", "159210", "159357", "159038", "159133", "159199", "159243",
             "111009", "111045", "167427", "167471", "167491", "167520", "167530", "167550"],
        )
        self.assertTrue(all(row["player_id"] == "18415" for row in candidates))

    def test_verified_fixture_scorecard_candidates_cover_bosisto_and_gilkes(self):
        expected = {
            "William Bosisto": ("8487", [
                "177743", "138128", "138006", "137921", "109973",
                "109965", "109941", "109929", "109893", "109813",
            ]),
            "Matthew Gilkes": ("14495", [
                "123287", "123210", "123144", "123127", "123089",
                "50524", "50361", "37081", "37007", "36987",
                "167427", "167471", "167491", "167520", "167530", "167550",
            ]),
            # The actual published squad spells his name "Matt Gilkes".
            "Matt Gilkes": ("14495", [
                "123287", "123210", "123144", "123127", "123089",
                "50524", "50361", "37081", "37007", "36987",
                "167427", "167471", "167491", "167520", "167530", "167550",
            ]),
        }
        for name, (player_id, match_ids) in expected.items():
            with self.subTest(player=name):
                candidates = merge_known_scorecard_candidates(name, [], "2027-01-02")
                self.assertEqual([row["match_id"] for row in candidates], match_ids)
                self.assertTrue(all(row["player_id"] == player_id for row in candidates))

    def test_fixture_candidates_include_all_seven_unresolved_squad_profiles(self):
        expected = {
            "Hugo Burdon": "54210",
            "Aidan O'Connor": "54836",
            "Joel Curtis": "52502",
            "Aneurin Donald": "10026",
            "Albert Esterhuysen": "1462973",
            "Calvin Harrison": "18415",
            "Will Malajczuk": "1462907",
        }
        for name, player_id in expected.items():
            with self.subTest(player=name):
                candidates = merge_known_scorecard_candidates(name, [], "2027-01-02")
                self.assertTrue(candidates)
                self.assertTrue(all(row["player_id"] == player_id for row in candidates))

    def test_bosisto_and_gilkes_fallback_candidates_are_fixture_scoped(self):
        for name in ("William Bosisto", "Matthew Gilkes", "Matt Gilkes"):
            with self.subTest(player=name):
                self.assertEqual(
                    merge_known_scorecard_candidates(name, [], "2027-01-01"), []
                )

    def test_google_candidates_are_appended_without_duplicate_match_ids(self):
        candidates = merge_known_scorecard_candidates("Calvin Harrison", [
            {"match_id": "159243", "player_id": "18415"},
            {"match_id": "159999", "player_id": "18415"},
        ], "2027-01-02")
        self.assertEqual(len(candidates), 18)
        self.assertEqual(candidates[-1]["match_id"], "159999")

    def test_verified_fallback_ids_are_not_reused_for_a_later_fixture(self):
        candidates = merge_known_scorecard_candidates("Calvin Harrison", [], "2027-01-10")
        self.assertEqual(candidates, [])

    def test_womens_google_search_uses_fixture_competition_and_both_teams(self):
        from urllib.parse import parse_qs, urlsplit

        queries = []
        html = (
            '<a href="https://www.cricbuzz.com/player-match-performance/match/159243/player/18415/batting">'
            'Player scorecard</a>'
        )

        def searcher(url):
            queries.append(parse_qs(urlsplit(url).query)["q"][0])
            return html

        found = google_cricbuzz_match_candidates(
            "Sample Women Player",
            "2027-01-02",
            searcher=searcher,
            target_gender="female",
            target_match={
                "competition": "Women's Super Smash 2026-27",
                "team_1": "Wellington Blaze Women",
                "team_2": "Otago Sparks Women",
            },
        )
        self.assertTrue(found)
        self.assertTrue(any("Women's Super Smash 2026-27" in query for query in queries))
        self.assertTrue(any("Wellington Blaze Women" in query for query in queries))
        self.assertTrue(any("Otago Sparks Women" in query for query in queries))
        self.assertFalse(any("T20 Blast" in query or "T20 Max" in query for query in queries))

    def test_google_search_returns_deduplicated_match_candidates(self):
        html = '<a href="https://www.cricbuzz.com/player-match-performance/match/159243/player/18415/batting">Calvin</a>'
        found = google_cricbuzz_match_candidates(
            "Calvin Harrison", "2026-12-30", "18415",
            searcher=lambda _url: html,
        )
        self.assertEqual([x["match_id"] for x in found], ["159243"])

    def test_google_search_keeps_generic_scorecard_candidate_with_known_player_id(self):
        html = (
            '<a href="https://www.cricbuzz.com/cricket-match-facts/159245/sample-t20-match">'
            'Calvin Harrison scorecard</a>'
        )
        found = google_cricbuzz_match_candidates(
            "Calvin Harrison", "2026-12-30", "18415",
            searcher=lambda _url: html,
        )
        self.assertEqual([x["match_id"] for x in found], ["159245"])
        self.assertIsNone(found[0]["player_id"])

    def test_scorecard_parser_extracts_exact_player_batting_bowling_and_opponent(self):
        row = cricbuzz_scorecard_record(
            self.scorecard(), "Calvin Harrison", "2026-12-30", "male",
            "159243", player_id="18415",
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["date"], "2026-07-18")
        self.assertEqual(row["opponent"], "Hampshire")
        self.assertEqual(row["venue"], "Edgbaston, Birmingham")
        self.assertEqual(row["format"], "T20")
        self.assertEqual(row["gender"], "male")
        self.assertEqual(row["match_id"], "cricbuzz_scorecard:159243")
        self.assertEqual(row["batting"]["runs"], 1)
        self.assertEqual(row["bowling"]["wickets"], 1)
        self.assertEqual(row["bowling"]["runs"], 32)

    def test_scorecard_parser_rejects_wrong_format_women_and_future_matches(self):
        self.assertIsNone(cricbuzz_scorecard_record(
            self.scorecard(matchFormat="ODI"), "Calvin Harrison", "2026-12-30",
            "male", "159243", player_id="18415",
        ))
        self.assertIsNone(cricbuzz_scorecard_record(
            self.scorecard(seriesName="Women's T20 Blast 2026"), "Calvin Harrison",
            "2026-12-30", "male", "159243", player_id="18415",
        ))
        self.assertIsNone(cricbuzz_scorecard_record(
            self.scorecard(matchStartTimestamp=1798668000000), "Calvin Harrison",
            "2026-12-30", "male", "159243", player_id="18415",
        ))

    def test_scorecard_parser_rejects_dls_no_result_and_missing_result(self):
        dls = self.scorecard()
        dls["status"] = "Northamptonshire won by 14 runs (DLS method)"
        self.assertIsNone(cricbuzz_scorecard_record(
            dls, "Calvin Harrison", "2026-12-30", "male", "159243", player_id="18415",
        ))
        no_result = self.scorecard()
        no_result["status"] = "No Result"
        self.assertIsNone(cricbuzz_scorecard_record(
            no_result, "Calvin Harrison", "2026-12-30", "male", "159243", player_id="18415",
        ))
        missing_result = self.scorecard()
        missing_result.pop("status")
        self.assertIsNone(cricbuzz_scorecard_record(
            missing_result, "Calvin Harrison", "2026-12-30", "male", "159243", player_id="18415",
        ))

    def test_verified_history_count_excludes_wrong_format_gender_and_future_rows(self):
        rows = [
            {"date": "2026-07-18", "format": "T20", "gender": "male",
             "match_id": "cricbuzz_scorecard:1", "opponent": "Team B",
             "source": "https://www.cricbuzz.com/api/mcenter/scorecard/1",
             "source_url": "https://www.cricbuzz.com/api/mcenter/scorecard/1",
             "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"}},
            {"date": "2026-07-17", "format": "ODI", "gender": "male",
             "match_id": "match-2", "source": "https://example.com/2",
             "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"}},
            {"date": "2026-07-16", "format": "T20", "gender": "female",
             "match_id": "match-3", "source": "https://example.com/3",
             "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"}},
            {"date": "2026-12-30", "format": "T20", "gender": "male",
             "match_id": "match-4", "source": "https://example.com/4",
             "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"}},
        ]
        rows[0]["verification"] = build_verification(
            "cricbuzz", rows[0]["source"], b'{"scorecard":1}',
            "2026-12-29T10:00:00+00:00", rows[0], "Example Player",
        )
        self.assertEqual(verified_t20_history_count(rows, "2026-12-30", "male", "Example Player"), 1)

    def test_google_candidates_that_fail_scorecard_verification_are_reported(self):
        player = {"name": "Unregistered Test Player", "recent_matches": []}
        with (
            patch(
                "scripts.fetch_google_player_histories.google_cricbuzz_match_candidates",
                return_value=[{"match_id": "12345"}],
            ),
            patch(
                "scripts.fetch_google_player_histories.fetch_cricbuzz_scorecard_json",
                return_value=("{}", {}),
            ),
            patch(
                "scripts.fetch_google_player_histories.cricbuzz_scorecard_record",
                return_value=None,
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "none passed exact player-identity"):
                collect_google_cricbuzz_scorecards(
                    player, "2026-12-30", target_gender="female",
                    target_match={"competition": "Women's Super Smash"},
                )

    def test_google_discovery_failure_is_raised_when_no_verified_fallback_history_exists(self):
        def blocked_search(_url):
            raise RuntimeError("Google search blocked by test fixture")

        player = {"name": "Unregistered Test Player", "recent_matches": []}
        with self.assertRaisesRegex(RuntimeError, "Google discovery"):
            collect_google_cricbuzz_scorecards(
                player,
                "2026-12-30",
                target_gender="female",
                searcher=blocked_search,
                fetcher=lambda _url: "",
            )

    def test_official_ca_evidence_is_not_replaced_by_cricbuzz_duplicate(self):
        fetched_at = "2026-12-29T10:00:00+00:00"
        ca = {
            "match_id": "ca_fixture_40739", "date": "2026-12-30", "match_date": "2026-12-30",
            "opponent": "Perth Scorchers", "format": "T20", "gender": "male",
            "venue": "ENGIE Stadium",
            "source": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40739",
            "source_url": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40739",
            "source_name": "Cricket Australia official scorecard", "fetched_at": fetched_at,
            "batting": {"runs": 19}, "bowling": {"wickets": 1},
        }
        ca["verification"] = build_verification(
            "cricket_australia", ca["source"], b'{"fixtureId":40739}',
            fetched_at, ca, "Hugo Burdon",
        )
        cricbuzz = {
            "match_id": "cricbuzz_scorecard:167550",
            "date": "2026-12-30", "match_date": "2026-12-30",
            "opponent": "Perth Scorchers", "format": "T20", "gender": "male",
            "venue": "ENGIE Stadium",
            "source": "https://www.cricbuzz.com/api/mcenter/scorecard/167550",
            "source_url": "https://www.cricbuzz.com/api/mcenter/scorecard/167550",
            "source_name": "Cricbuzz scorecard", "fetched_at": fetched_at,
            "batting": {"runs": 19}, "bowling": {"wickets": 1},
        }
        cricbuzz["verification"] = build_verification(
            "cricbuzz", cricbuzz["source"], b'{"matchId":167550}',
            fetched_at, cricbuzz, "Hugo Burdon",
        )
        merged = merge_history_records([ca], [cricbuzz])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["match_id"], "ca_fixture_40739")
        self.assertEqual(merged[0]["source"], ca["source"])
        self.assertTrue(verify_record(merged[0], "Hugo Burdon")[0])

    def test_verified_rows_are_not_crowded_out_by_newer_unverified_rows(self):
        legacy = []
        for i in range(10):
            legacy.append({
                "match_id": f"legacy-{i}", "date": f"2026-11-{i + 1:02d}",
                "match_date": f"2026-11-{i + 1:02d}", "opponent": f"Legacy Opponent {i}",
                "format": "T20", "gender": "male",
                "source": "https://www.cricbuzz.com/api/mcenter/scorecard/90000",
                "source_url": "https://www.cricbuzz.com/api/mcenter/scorecard/90000",
                "source_name": "Cricbuzz scorecard",
                "fetched_at": "2026-12-29T10:00:00+00:00",
                "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"},
            })
        verified = {
            "match_id": "cricbuzz_scorecard:159243",
            "date": "2026-10-01", "match_date": "2026-10-01",
            "opponent": "Verified Opponent", "format": "T20", "gender": "male",
            "source": "https://www.cricbuzz.com/api/mcenter/scorecard/159243",
            "source_url": "https://www.cricbuzz.com/api/mcenter/scorecard/159243",
            "source_name": "Cricbuzz scorecard",
            "fetched_at": "2026-12-29T10:00:00+00:00",
            "batting": {"runs": 12}, "bowling": {"status": "did_not_bowl"},
        }
        verified["verification"] = build_verification(
            "cricbuzz", verified["source"], b'{"verified":true}',
            verified["fetched_at"], verified, "Calvin Harrison",
        )
        merged = merge_history_records(legacy, [verified])
        self.assertEqual(len(merged), 10)
        self.assertEqual(merged[0]["match_id"], "cricbuzz_scorecard:159243")
        self.assertTrue(verify_record(merged[0], "Calvin Harrison")[0])

    def test_verified_google_row_upgrades_matching_legacy_profile_row(self):
        legacy = {
            "match_id": "legacy-profile-row",
            "date": "2026-07-18", "match_date": "2026-07-18",
            "opponent": "Hampshire", "format": "T20", "gender": "male",
            "source": "https://www.cricbuzz.com/api/mcenter/scorecard/159243",
            "source_url": "https://www.cricbuzz.com/api/mcenter/scorecard/159243",
            "source_name": "Cricbuzz scorecard",
            "fetched_at": "2026-12-29T10:00:00+00:00",
            "batting": {"runs": 1}, "bowling": {"wickets": 1},
        }
        verified = dict(legacy)
        verified["match_id"] = "cricbuzz_scorecard:159243"
        verified["verification"] = build_verification(
            "cricbuzz", verified["source"], b'{"matchId":159243}',
            verified["fetched_at"], verified, "Calvin Harrison",
        )
        merged = merge_history_records([legacy], [verified])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["match_id"], "cricbuzz_scorecard:159243")
        self.assertTrue(verify_record(merged[0], "Calvin Harrison")[0])

    def test_merging_different_provider_ids_never_mixes_scorecard_evidence(self):
        fetched_at = "2026-12-29T10:00:00+00:00"
        cricsheet = {
            "match_id": "1545514", "date": "2026-12-30", "match_date": "2026-12-30",
            "opponent": "Perth Scorchers", "format": "T20", "gender": "male",
            "venue": "ENGIE Stadium", "source": "https://cricsheet.org/downloads/all_json.zip",
            "source_url": "https://cricsheet.org/downloads/all_json.zip",
            "source_name": "Cricsheet T20 archive", "fetched_at": fetched_at,
            "batting": {"runs": 19}, "bowling": {"wickets": 1},
        }
        cricsheet["verification"] = build_verification(
            "cricsheet", cricsheet["source"], b'{"match_id":"1545514"}',
            fetched_at, cricsheet, "Hugo Burdon",
        )
        cricbuzz = {
            "match_id": "cricbuzz_scorecard:167550",
            "date": "2026-12-30", "match_date": "2026-12-30",
            "opponent": "Perth Scorchers", "format": "T20", "gender": "male",
            "venue": "ENGIE Stadium",
            "source": "https://www.cricbuzz.com/api/mcenter/scorecard/167550",
            "source_url": "https://www.cricbuzz.com/api/mcenter/scorecard/167550",
            "source_name": "Cricbuzz scorecard", "fetched_at": fetched_at,
            "batting": {"runs": 19}, "bowling": {"wickets": 1},
        }
        cricbuzz["verification"] = build_verification(
            "cricbuzz", cricbuzz["source"], b'{"match_id":"167550"}',
            fetched_at, cricbuzz, "Hugo Burdon",
        )
        merged = merge_history_records([cricsheet], [cricbuzz])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["match_id"], "cricbuzz_scorecard:167550")
        self.assertEqual(merged[0]["source"], cricbuzz["source"])
        self.assertTrue(verify_record(merged[0], "Hugo Burdon")[0])

    def test_google_cricbuzz_collector_persists_hashed_real_scorecard_id(self):
        html = '<a href="https://www.cricbuzz.com/player-match-performance/match/159243/player/18415/batting">Calvin</a>'
        payload = self.scorecard()
        player = {"name": "Calvin Harrison", "recent_matches": []}
        added = collect_google_cricbuzz_scorecards(
            player, "2026-12-30", target_gender="male",
            searcher=lambda _url: html,
            fetcher=lambda _url: json.dumps(payload),
        )
        self.assertEqual(added, 1)
        self.assertEqual(player["history_verified_records"], 1)
        self.assertEqual(player["recent_matches"][0]["match_id"], "cricbuzz_scorecard:159243")
        self.assertEqual(len(player["recent_matches"][0]["content_sha256"]), 64)
        self.assertEqual(player["recent_matches"][0]["source_name"], "Cricbuzz scorecard")
        self.assertTrue(verify_record(player["recent_matches"][0], "Calvin Harrison")[0])


if __name__ == "__main__":
    unittest.main()
