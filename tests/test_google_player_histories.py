import unittest
import json
from pathlib import Path

from scripts.fetch_google_player_histories import (
    GooglePlayerProfileParser, ProfileIdentityParser, resolve_google_profile,
    collect_player_history, GoogleCricbuzzPerformanceParser,
    cricbuzz_scorecard_record, google_cricbuzz_match_candidates,
    collect_google_cricbuzz_scorecards, verified_t20_history_count,
    merge_known_scorecard_candidates, collection_failure_reason,
    classify_google_search_error, validate_google_search_page,
    parse_cricmetric_scorecard, google_cricmetric_match_candidates,
)


class GooglePlayerHistoryDiscoveryTests(unittest.TestCase):
    def test_source_failure_does_not_block_when_verified_history_is_complete(self):
        reason = collection_failure_reason(10, ["ESPNcricinfo: HTTP 403"], "complete_last_10")
        self.assertIsNone(reason)

    def test_source_failure_blocks_when_verified_history_remains_incomplete(self):
        reason = collection_failure_reason(6, ["ESPNcricinfo: HTTP 403"], "partial_verified_history")
        self.assertEqual(reason, "ESPNcricinfo: HTTP 403")

    def test_low_record_count_without_source_error_remains_a_readiness_failure(self):
        reason = collection_failure_reason(8, [], "partial_verified_history")
        self.assertEqual(reason, "Only 8/10 verified T20-family records after Cricbuzz, Cricmetric and ESPN Google searches.")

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

    def test_registry_profile_candidate_is_used_when_google_returns_no_links(self):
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

    def test_registry_profile_does_not_hide_google_403(self):
        import urllib.error
        error = urllib.error.HTTPError("https://www.google.com/search", 403, "blocked", {}, None)
        with self.assertRaisesRegex(RuntimeError, "search_blocked_403"):
            resolve_google_profile(
                "Hugo Burdon",
                searcher=lambda _url: (_ for _ in ()).throw(error),
                fetcher=lambda _url: '<title>Hugo Burdon Profile - ESPNcricinfo</title>',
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

    def test_google_profile_summary_rows_are_diagnostic_only(self):
        google_html = (
            '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        )
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        matches_html = '''
        <table>
          <tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>
          <tr>
            <td><a href="https://www.espncricinfo.com/series/example/scorecard/98765/full-scorecard">Team A vs Team B</a></td>
            <td>34</td><td>1/20</td><td>10-Dec-2026</td><td>Ground</td><td>T20</td>
          </tr>
        </table>
        '''
        def fetcher(url):
            if url.endswith("/matches"):
                return matches_html
            return profile_html
        player = {
            "name": "Sample Player",
            "recent_matches": [{
                "date": "2026-12-10", "opponent": "Legacy Summary",
                "match_id": "espn_scorecard:98764",
                "source": "https://www.espncricinfo.com/series/example/scorecard/98764/full-scorecard",
                "source_url": "https://www.espncricinfo.com/series/example/scorecard/98764/full-scorecard",
                "source_name": "ESPNcricinfo scorecard",
                "fetched_at": "2026-12-10T12:00:00Z",
                "batting": {"runs": 12}, "bowling": {"status": "did_not_bowl"},
            }],
            "history_verified_records": 2, "history_status": "partial_verified_history",
        }
        count = collect_player_history(
            player, "2026-12-28",
            searcher=lambda _url: google_html,
            fetcher=fetcher,
        )
        self.assertEqual(count, 0)
        self.assertEqual(player["recent_matches"], [])
        # The only retained row was ESPN-hosted legacy profile data and is
        # intentionally purged; its old count/status cannot survive the purge.
        self.assertEqual(player["history_verified_records"], 0)
        self.assertEqual(player["history_status"], "partial_verified_history")
        self.assertEqual(len(player["espn_profile_summary_diagnostics"]), 1)
        diagnostic = player["espn_profile_summary_diagnostics"][0]
        self.assertEqual(diagnostic["diagnostic_source"], "ESPNcricinfo profile match summary")
        self.assertNotIn("match_id", diagnostic)
        self.assertNotIn("source_url", diagnostic)
        self.assertNotIn("fetched_at", diagnostic)
        self.assertEqual(diagnostic["identity_status"], "name_match_only_unverified")
        self.assertEqual(verified_t20_history_count(player["recent_matches"], "2026-12-28", "male"), 0)

    def test_ten_google_profile_summary_rows_never_complete_history(self):
        google_html = '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        rows = "".join(
            f'<tr><td><a href="https://www.espncricinfo.com/series/example/scorecard/{90000+i}/full-scorecard">Team A vs Team B</a></td>'
            f'<td>34</td><td>1/20</td><td>{i:02d}-Dec-2026</td><td>Ground</td><td>T20</td></tr>'
            for i in range(1, 11)
        )
        matches_html = '<table><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>' + rows + '</table>'
        def fetcher(url):
            return matches_html if url.endswith("/matches") else profile_html
        player = {"name": "Sample Player", "recent_matches": [], "history_verified_records": 0}
        count = collect_player_history(player, "2026-12-28",
            searcher=lambda _url: google_html, fetcher=fetcher)
        self.assertEqual(count, 0)
        self.assertEqual(player["recent_matches"], [])
        self.assertNotEqual(player.get("history_status"), "complete_last_10")
        self.assertEqual(player["history_verified_records"], 0)
        self.assertEqual(len(player["espn_profile_summary_diagnostics"]), 10)

    def test_google_401_403_and_challenges_are_classified_as_blocked(self):
        import urllib.error
        for status in (401, 403):
            with self.subTest(status=status):
                error = urllib.error.HTTPError("https://www.google.com/search", status, "blocked", {}, None)
                reason = classify_google_search_error(error, "Google profile discovery")
                self.assertIn(f"search_blocked_{status}", reason)
        self.assertIn("search_challenge", classify_google_search_error(RuntimeError("CAPTCHA recaptcha challenge")))
        self.assertIn("search_challenge_consent", classify_google_search_error(RuntimeError("consent.google.com before you continue")))
        for status in (401, 403):
            with self.subTest(page_status=status):
                page = type("Response", (), {"status_code": status, "text": "blocked"})()
                with self.assertRaisesRegex(RuntimeError, f"search_blocked_{status}"):
                    validate_google_search_page(page)


    def test_google_discovered_womens_history_is_tagged_female(self):
        google_html = '<a href="https://www.espncricinfo.com/cricketers/sample-player-12345">Sample Player</a>'
        profile_html = '<title>Sample Player Profile - ESPNcricinfo</title>'
        matches_html = """
        <table><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr>
        <tr><td><a href="https://www.espncricinfo.com/series/example/scorecard/98766/full-scorecard">SA W vs IND W</a></td>
        <td>34</td><td>1/20</td><td>10-Dec-2026</td><td>Ground</td><td>T20I</td></tr></table>
        """
        def fetcher(url):
            return matches_html if url.endswith("/matches") else profile_html
        player = {"name": "Sample Player", "recent_matches": []}
        collect_player_history(player, "2026-12-28", target_gender="female",
            searcher=lambda _url: google_html, fetcher=fetcher)
        self.assertEqual(player["recent_matches"], [])
        self.assertEqual(player["espn_profile_summary_diagnostics"][0]["gender"], "female")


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

    def test_cricbuzz_google_403_is_preserved_when_no_fallback_exists(self):
        from unittest.mock import patch
        with patch("scripts.fetch_google_player_histories.google_cricbuzz_match_candidates",
                   side_effect=RuntimeError("search_blocked_403: Google refused discovery")):
            with self.assertRaisesRegex(RuntimeError, "search_blocked_403"):
                collect_google_cricbuzz_scorecards(
                    {"name": "Player Without Registry Candidate"},
                    "2026-12-31", searcher=lambda _url: None,
                    fetcher=lambda _url: None,
                )

    def test_verified_calvin_fallback_ids_are_used_when_google_returns_no_candidates(self):
        candidates = merge_known_scorecard_candidates("Calvin Harrison", [], "2026-12-30")
        self.assertEqual(len(candidates), 9)
        self.assertEqual(
            [row["match_id"] for row in candidates],
            ["176470", "176481", "176485", "159210", "159357", "159038", "159133", "159199", "159243"],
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
            ]),
            # The actual published squad spells his name "Matt Gilkes".
            "Matt Gilkes": ("14495", [
                "123287", "123210", "123144", "123127", "123089",
                "50524", "50361", "37081", "37007", "36987",
            ]),
        }
        for name, (player_id, match_ids) in expected.items():
            with self.subTest(player=name):
                candidates = merge_known_scorecard_candidates(name, [], "2026-12-30")
                self.assertEqual([row["match_id"] for row in candidates], match_ids)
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
        ], "2026-12-30")
        self.assertEqual(len(candidates), 10)
        self.assertEqual(candidates[-1]["match_id"], "159999")

    def test_verified_fallback_ids_are_not_reused_for_a_later_fixture(self):
        candidates = merge_known_scorecard_candidates("Calvin Harrison", [], "2027-01-10")
        self.assertEqual(candidates, [])

    def test_google_search_returns_deduplicated_match_candidates(self):
        html = '<a href="https://www.cricbuzz.com/player-match-performance/match/159243/player/18415/batting">Calvin</a>'
        found = google_cricbuzz_match_candidates(
            "Calvin Harrison", "2026-12-30", "18415",
            searcher=lambda _url: html,
        )
        self.assertEqual([x["match_id"] for x in found], ["159243"])

    def test_alternate_cricbuzz_scorecard_url_family_is_parsed(self):
        from scripts.fetch_google_player_histories import GoogleCricbuzzPerformanceParser

        parser = GoogleCricbuzzPerformanceParser()
        parser.feed(
            '<a href="https://m.cricbuzz.com/cricket-match/12345/example-match">'
            'scorecard</a>'
        )
        self.assertEqual(parser.matches[0]["match_id"], "12345")
        self.assertIsNone(parser.matches[0]["player_id"])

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
            {"date": "2026-07-18", "format": "Men's T20", "gender": "Men",
             "match_id": "match-1", "source": "https://example.com/1",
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
        self.assertEqual(verified_t20_history_count(rows, "2026-12-30", "male"), 1)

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



    def test_parses_full_cricmetric_t20_scorecard_for_exact_player_row(self):
        html = """
        <div class="panel panel-default">
          <div class="panel-heading"><b>
            <a href="https://cricmetric.com/team.py?team=Melbourne%20Renegades%20Academy">Melbourne Renegades Academy</a>
            vs <a href="https://cricmetric.com/team.py?team=Adelaide%20Strikers%20Academy">Adelaide Strikers Academy</a>
          </b><br>Aug 22, 2025 |
          <a href="https://cricmetric.com/venue.py?venue=Cazalys%20Arena&amp;format=OTHER_T20&amp;category=Men">Cazalys Arena</a>
          </div>
          <div class="panel-body"><div>Melbourne Renegades Academy won the match</div></div>
          <div class="panel-heading">Melbourne Renegades Academy Inning : 134/9 (20.0 ov)</div>
          <table class="table"><tbody>
            <tr><th>Batter</th><th>R</th><th>B</th><th>SR</th><th>4s</th><th>6s</th><th>WPA</th></tr>
            <tr><td class="player"><a href="https://cricmetric.com/playerstats.py?player=MW%20Archer">MW Archer</a><br><div>not out</div></td>
              <td class="number">24</td><td class="number">14</td><td class="number">171.4</td>
              <td class="number">4</td><td class="number">0</td><td class="number">0.083</td></tr>
          </tbody></table>
        </div>
        """
        record = parse_cricmetric_scorecard(
            html, "Michael Archer", "2027-01-01", "male", "tet2025_22"
        )
        self.assertIsNotNone(record)
        self.assertEqual(record["date"], "2025-08-22")
        self.assertEqual(record["opponent"], "Adelaide Strikers Academy")
        self.assertEqual(record["batting"]["runs"], 24)
        self.assertEqual(record["batting"]["balls"], 14)
        self.assertEqual(record["bowling"]["status"], "did_not_bowl")
        self.assertEqual(record["source_name"], "Cricmetric scorecard")
        self.assertEqual(record["match_id"], "cricmetric_tet2025_22")

    def test_rejects_cricmetric_no_result_scorecard(self):
        html = """
        <div class="panel-heading">
          <a href="https://cricmetric.com/team.py?team=Melbourne%20Renegades%20Academy">Melbourne Renegades Academy</a>
          vs <a href="https://cricmetric.com/team.py?team=Adelaide%20Strikers%20Academy">Adelaide Strikers Academy</a>
          Aug 22, 2025 |
          <a href="https://cricmetric.com/venue.py?venue=Cazalys&amp;format=OTHER_T20&amp;category=Men">Cazalys</a>
        </div>
        <div>No result</div>
        """
        self.assertIsNone(parse_cricmetric_scorecard(
            html, "Michael Archer", "2027-01-01", "male", "tet2025_22"
        ))

    def test_google_cricmetric_discovery_unwraps_result_urls(self):
        html = (
            '<a href="/url?q=https%3A%2F%2Fcricmetric.com%2Fmatch%2Ftet2025_22">'
            'Top End T20 scorecard</a>'
        )
        candidates, errors = google_cricmetric_match_candidates(
            "Michael Archer", searcher=lambda _url: html
        )
        self.assertIn("tet2025_22", candidates)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()


class DuckDuckGoFallbackDiscoveryTests(unittest.TestCase):
    def test_ddg_redirect_parser_unwraps_direct_source_url(self):
        from scripts.fetch_google_player_histories import duckduckgo_search_links
        target = "https://www.cricbuzz.com/player-match-performance/match/159243/player/18415/batting"
        html = '<a href="https://duckduckgo.com/l/?uddg=' + __import__("urllib.parse", fromlist=["quote"]).quote(target, safe="") + '">result</a>'
        links = duckduckgo_search_links("sample query", searcher=lambda _url: html)
        self.assertEqual(links, [target])

    def test_cricbuzz_discovery_uses_ddg_when_google_has_no_parseable_links(self):
        from scripts.fetch_google_player_histories import google_cricbuzz_match_candidates
        target = "https://www.cricbuzz.com/player-match-performance/match/159243/player/18415/batting"
        ddg_html = '<a href="' + target + '">Calvin Harrison</a>'
        def searcher(url):
            return ddg_html if "html.duckduckgo.com" in url else "<html><body>no links</body></html>"
        candidates = google_cricbuzz_match_candidates("Calvin Harrison", "2026-12-30", "18415", searcher=searcher)
        self.assertEqual(candidates, [{"match_id": "159243", "player_id": "18415", "url": target}])

    def test_espn_profile_discovery_uses_ddg_when_google_has_no_parseable_links(self):
        from scripts.fetch_google_player_histories import google_profile_candidates
        target = "https://www.espncricinfo.com/cricketers/sample-player-12345"
        ddg_html = '<a href="' + target + '">Sample Player profile</a>'
        def searcher(url):
            return ddg_html if "html.duckduckgo.com" in url else "<html><body>no links</body></html>"
        candidates = google_profile_candidates("Sample Player", searcher=searcher)
        self.assertEqual(candidates, [{
            "url": target, "slug": "sample-player", "player_id": "12345",
            "label": "result",
        }])

    def setUp(self):
        from scripts import fetch_google_player_histories as module
        module._DDG_BREAKER.update({"open": False, "reason": ""})

    def test_http_202_opens_run_wide_ddg_breaker(self):
        import urllib.error
        from scripts import fetch_google_player_histories as module
        calls = []

        def deferred(url):
            calls.append(url)
            raise urllib.error.HTTPError(url, 202, "Accepted", {}, None)

        with self.assertRaisesRegex(module.DuckDuckGoChallengeError, "HTTP 202"):
            module.duckduckgo_search_links("first query", searcher=deferred)
        self.assertEqual(module.duckduckgo_search_links("second query", searcher=deferred), [])
        self.assertEqual(len(calls), 1)

    def test_http_200_challenge_html_opens_run_wide_ddg_breaker(self):
        from scripts import fetch_google_player_histories as module
        calls = []

        def challenged(url):
            calls.append(url)
            return "<html><div class='anomaly-modal'>automated requests</div></html>"

        with self.assertRaisesRegex(module.DuckDuckGoChallengeError, "challenge HTML"):
            module.duckduckgo_search_links("first query", searcher=challenged)
        self.assertEqual(module.duckduckgo_search_links("second query", searcher=challenged), [])
        self.assertEqual(len(calls), 1)

