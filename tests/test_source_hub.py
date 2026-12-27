import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from source_hub import SOURCE_ADAPTERS, build_hub, query_hub, is_completed_match_before_target, is_completed_team_form_before_target
from unittest.mock import patch
import fetch_opencricket_profiles as opencricket
import fetch_official_league_sources as official_leagues


class CentralSourceHubTests(unittest.TestCase):
    def sample(self):
        return {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-24"},
            "h2h_last_5": [{
                "date": "2026-12-01", "teams": "A vs B", "score": "160/5 vs 155/8",
                "result": "A won by 5 runs", "source": "https://cricsheet.org/downloads/all_json.zip",
                "match_id": "match-1",
            }],
            "venue_last_10_matches": [{
                "date": "2026-12-01", "teams": "A vs B", "score": "160/5 vs 155/8",
                "result": "A won by 5 runs", "venue": "Ground X",
                "source": "https://fenstats.in/venue/ground-x", "match_id": "match-1",
            }],
            "same_ground_last_5": {"verified": True, "matches": [{
                "date": "2026-12-01", "teams": "A vs B", "score": "160/5 vs 155/8",
                "result": "A won by 5 runs", "venue": "Ground X",
                "source": "https://fenstats.in/venue/ground-x", "match_id": "match-1",
            }]},
            "team_last_5": {"A": [], "B": []},
            "teams": [{
                "name": "A", "players": [{
                    "name": "Player One", "role": "Batter", "recent_matches": [{
                        "date": "2026-11-30", "opponent": "B", "match_id": "match-2",
                        "source": "https://www.espncricinfo.com/series/x/scorecard/2",
                        "batting": {"runs": 40}, "bowling": {"status": "did_not_bowl"},
                    }],
                }],
            }],
        }

    def test_central_adapter_registry_points_to_existing_collectors(self):
        import run_source_adapters
        for adapter in run_source_adapters.SOURCE_ADAPTERS:
            with self.subTest(adapter=adapter["command"]):
                self.assertTrue((ROOT / "scripts" / adapter["command"]).is_file())
        from source_hub import SOURCE_REGISTRY, _infer_provider
        providers = {item["provider"] for item in run_source_adapters.SOURCE_ADAPTERS}
        self.assertTrue(providers.issubset(set(SOURCE_REGISTRY)))
        self.assertEqual(_infer_provider("https://pavilion-cricket.com/tdcc/archive"), "pavilion_t20_max")
        self.assertNotIn("fancode", providers)
        self.assertNotIn("openrouter", providers)
        google_adapter = next(item for item in run_source_adapters.SOURCE_ADAPTERS if item["provider"] == "google_discovered")
        self.assertEqual(google_adapter["command"], "google_data_room_bridge.py")
        self.assertNotIn("fetch_google_discovered_venue.py", {
            item["command"] for item in run_source_adapters.SOURCE_ADAPTERS
        })

    def test_google_discovery_runs_after_primary_source_adapters(self):
        import run_source_adapters
        priorities = run_source_adapters.PROVIDER_PRIORITY
        self.assertGreater(priorities["google_discovered"], priorities["espncricinfo"])
        self.assertGreater(priorities["google_discovered"], priorities["fenstats"])
        self.assertGreater(priorities["google_discovered"], priorities["official_league_sources"])
        self.assertEqual(
            run_source_adapters.GOOGLE_GAP_FILL_RESERVE_SECONDS,
            run_source_adapters.PROVIDER_TIMEOUT_CAPS["google_discovered"],
        )

    def test_central_adapter_runner_continues_after_provider_failure(self):
        import subprocess
        import run_source_adapters
        adapters = (
            {"provider": "provider_a", "command": "one.py", "timeout": 1},
            {"provider": "provider_b", "command": "two.py", "timeout": 1},
        )
        outcomes = [
            subprocess.CompletedProcess(args=[], returncode=1),
            subprocess.CompletedProcess(args=[], returncode=0),
        ]
        with patch.object(run_source_adapters, "SOURCE_ADAPTERS", adapters):
            with patch.object(run_source_adapters.subprocess, "run", side_effect=outcomes) as mocked:
                self.assertEqual(run_source_adapters.run_adapters(), 0)
        self.assertEqual(mocked.call_count, 2)

    def test_completed_match_filter_excludes_future_scheduled_and_incomplete_rows(self):
        target = "2026-12-24"
        completed = {"date": "2026-12-01", "teams": "A vs B", "score": "160/5 vs 155/8", "result": "A won by 5 runs"}
        future = dict(completed, date=target)
        scheduled = {"date": "2026-12-20", "teams": "A vs B", "score": "", "result": ""}
        incomplete = dict(completed, result="")
        self.assertTrue(is_completed_match_before_target(completed, target))
        self.assertFalse(is_completed_match_before_target(future, target))
        self.assertFalse(is_completed_match_before_target(scheduled, target))
        self.assertFalse(is_completed_match_before_target(incomplete, target))
        self.assertFalse(is_completed_match_before_target(completed, "bad-date"))
        # A scorecard with a placeholder result must not qualify for historical samples.
        self.assertFalse(is_completed_match_before_target(dict(completed, result="Scheduled"), target))
        # A future date must remain excluded even if the feed already supplies scores.
        self.assertFalse(is_completed_match_before_target(dict(completed, date="2026-12-25"), target))

    def test_image_renderer_compiles_and_fallback_filter_logic_excludes_future_rows(self):
        import py_compile
        import tempfile
        renderer_path = ROOT / "scripts" / "render_template_image.py"
        with tempfile.TemporaryDirectory() as tmp:
            py_compile.compile(str(renderer_path), cfile=str(Path(tmp) / "renderer.pyc"), doraise=True)

        target = "2026-12-24"
        venue_key = "ground x"
        rows = [
            {"date": "2026-12-01", "venue": "Ground X", "result": "A won by 5 runs"},
            {"date": "2026-12-24", "venue": "Ground X", "result": "B won by 2 runs"},
            {"date": "2026-12-25", "venue": "Ground X", "result": "A won by 5 runs"},
            {"date": "2026-12-01", "venue": "Other Ground", "result": "A won by 5 runs"},
            {"date": "2026-12-20", "venue": "Ground X", "result": "Scheduled"},
        ]
        rows = [dict(r, teams="A vs B", score="160/5 vs 155/8") for r in rows]
        filtered = [r for r in rows
                    if is_completed_match_before_target(r, target)
                    and venue_key in " ".join(str(r.get("venue") or "").casefold().split())]
        self.assertEqual(filtered, [rows[0]])

    def test_redirect_destination_must_remain_on_approved_official_domain(self):
        from verify_official_board_xi import valid_official_url
        self.assertTrue(valid_official_url("https://www.bcci.tv/articles/example"))
        self.assertFalse(valid_official_url("https://attacker.example/redirected-page"))

    def test_workbook_xi_validation_requires_exact_fixture_and_distinct_eleven_names(self):
        from build_report import verified_xi_names
        key = "A|B|2026-12-24"
        names = ["Player " + str(i) for i in range(11)]
        xi = {"status": "confirmed", "target_match_key": key, "teams": {"A": names}}
        self.assertEqual(len(verified_xi_names(xi, "A", key)), 11)
        xi["teams"]["A"] = names[:10] + [names[0]]
        self.assertIsNone(verified_xi_names(xi, "A", key))
        self.assertIsNone(verified_xi_names(xi, "A", "wrong-fixture"))

    def test_same_fixture_is_one_record_reused_by_multiple_sections_and_sources(self):
        hub = build_hub(self.sample())
        matches = query_hub(hub, record_types=["match"])
        self.assertEqual(len(matches), 1)
        self.assertEqual(set(matches[0]["sections"]), {
            "h2h_last_5", "venue_last_10_matches", "same_ground_last_5"
        })
        self.assertEqual(set(matches[0]["source_providers"]), {"cricsheet", "fenstats"})

    def test_any_section_can_query_shared_provider_records(self):
        hub = build_hub(self.sample())
        # Player appearance is available through the same shared query interface.
        rows = query_hub(hub, record_types=["player_appearance"], providers=["espncricinfo"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["player"], "Player One")
        self.assertEqual(rows[0]["data"]["batting"]["runs"], 40)

    def test_team_form_scorecard_is_reusable_by_h2h_and_venue_queries(self):
        data = self.sample()
        data["h2h_last_5"] = []
        data["venue_last_10_matches"] = []
        data["same_ground_last_5"] = {"matches": []}
        data["team_last_5"] = {
            "A": [{
                "date": "2026-12-01", "team": "A", "opponent": "B",
                "score": "160/5", "opponent_score": "155/8",
                "result": "A won by 5 runs", "venue": "Ground X",
                "source": "https://www.espncricinfo.com/series/x/scorecard/1",
            }],
            "B": [],
        }
        hub = build_hub(data)
        matches = query_hub(hub, record_types=["match"], providers=["espncricinfo"])
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["data"]["teams"], "A vs B")
        self.assertEqual(matches[0]["data"]["score"], "160/5 vs 155/8")
        self.assertIn("team_last_5", matches[0]["sections"])
        form = query_hub(hub, record_types=["team_form"], providers=["espncricinfo"])
        self.assertEqual(len(form), 1)

    def test_unprovenanced_records_are_not_marked_source_present(self):
        data = self.sample()
        data["h2h_last_5"][0].pop("source")
        hub = build_hub(data)
        row = query_hub(hub, record_types=["match"], sections=["h2h_last_5"])[0]
        self.assertEqual(row["verification_status"], "unverified")

    def test_additional_first_party_and_api_providers_are_classified(self):
        from source_hub import _infer_provider, SOURCE_REGISTRY
        self.assertEqual(_infer_provider("https://www.bcci.tv/international/"), "bcci")
        self.assertEqual(_infer_provider("https://www.ecb.co.uk/england/"), "ecb")
        self.assertEqual(_infer_provider("https://developer.sportradar.com/cricket/reference/cricket-overview"), "sportradar")
        self.assertEqual(_infer_provider("https://www.cricketapi.com/v5/graphql/docs"), "roanuz")
        self.assertEqual(_infer_provider("https://stats.acscricket.com/cgi-bin/search.cgi"), "acs_online_records")
        self.assertEqual(_infer_provider("https://opencricketapi.com/v1/players/player_cs_abc"), "opencricket")
        self.assertEqual(SOURCE_REGISTRY["opencricket"]["integration"], "active_optional")
        self.assertEqual(SOURCE_REGISTRY["acs_online_records"]["integration"], "candidate")
        self.assertEqual(SOURCE_REGISTRY["bcci"]["integration"], "candidate")
        self.assertEqual(SOURCE_REGISTRY["official_league_sources"]["record_types"], ["fixture"])
        self.assertEqual(SOURCE_REGISTRY["tigzig"]["integration"], "excluded")
        for league in ("bbl", "bpl", "sa20"):
            self.assertEqual(SOURCE_REGISTRY[league]["record_types"], ["fixture"])
        self.assertEqual(SOURCE_REGISTRY["cricsheet"]["integration"], "active")
        self.assertEqual(_infer_provider("https://www.cricmetric.com/player-stats/"), "cricmetric")
        self.assertEqual(_infer_provider("https://www.cricket.com/"), "cricket_com")
        self.assertEqual(_infer_provider("https://www.wisden.com/cricket-news/"), "wisden")
        self.assertEqual(_infer_provider("https://www.bbc.com/sport/cricket"), "bbc_sport_cricket")
        self.assertEqual(_infer_provider("https://www.skysports.com/cricket"), "sky_sports_cricket")
        self.assertEqual(_infer_provider("https://www.icc.tv/"), "icc_tv")
        self.assertEqual(_infer_provider("https://www.youtube.com/@Cricket"), "cricket_channel")
        self.assertEqual(_infer_provider("https://www.youtube.com/@Cricket/videos"), "cricket_channel")
        self.assertEqual(_infer_provider("https://www.youtube.com/@fakecricket"), "other")
        for source in ("cricmetric", "cricket_com", "wisden", "bbc_sport_cricket",
                       "sky_sports_cricket", "icc_tv", "cricket_channel"):
            self.assertEqual(SOURCE_REGISTRY[source]["integration"], "candidate")
        self.assertEqual(_infer_provider("https://api.cricketdatabase.com/v1/players/joe-root/stats"), "cricket_database")
        self.assertEqual(_infer_provider("https://github.com/patilamay/cricstats"), "cricstats")
        self.assertEqual(_infer_provider("https://cricketwise.org/data-sources/"), "cricketwise")
        self.assertEqual(_infer_provider("https://www.bigbash.com.au/"), "bbl")
        self.assertEqual(_infer_provider("https://www.bplt20.com.bd/"), "bpl")
        self.assertEqual(_infer_provider("https://www.sa20.co.za/"), "sa20")
        self.assertEqual(SOURCE_REGISTRY["bbl"]["tier"], "first_party_league")
        self.assertEqual(SOURCE_REGISTRY["bpl"]["tier"], "first_party_league")
        self.assertEqual(SOURCE_REGISTRY["sa20"]["tier"], "first_party_league")
        self.assertEqual(_infer_provider("https://www.kncb.nl/en/news/example"), "kncb")
        self.assertEqual(_infer_provider("https://www.hkcricket.org/news/example"), "cricket_hong_kong")
        self.assertEqual(_infer_provider("https://cricketnepal.org.np/news/example"), "cricket_nepal")
        self.assertEqual(_infer_provider("https://www.cricketmalaysia.com/news/example"), "cricket_malaysia")
        self.assertEqual(_infer_provider("https://www.cricketnamibia.com/news/example"), "cricket_namibia")
        self.assertEqual(_infer_provider("https://www.cricketscotland.com/news/example"), "cricket_scotland")
        self.assertEqual(_infer_provider("https://www.emiratescricket.com/news/example"), "emirates_cricket")
        self.assertEqual(_infer_provider("https://usacricket.org/news/example"), "usa_cricket")
        self.assertEqual(_infer_provider("https://www.ugandacricket.com/news/example"), "uganda_cricket")
        self.assertEqual(SOURCE_REGISTRY["cricket_database"]["integration"], "candidate")
        self.assertEqual(SOURCE_REGISTRY["cricket_database"]["daily_limit"], 50)
        self.assertEqual(SOURCE_REGISTRY["cricstats"]["lineage"], "cricsheet_plus_wikipedia")
        self.assertEqual(SOURCE_REGISTRY["cricketwise"]["lineage"], "cricsheet_derived")

    def test_official_xi_name_match_requires_complete_name_boundaries(self):
        from verify_official_board_xi import visible_name_match
        self.assertTrue(visible_name_match("Playing XI: Ann Smith and John Doe", "Ann Smith"))
        self.assertFalse(visible_name_match("Playing XI: Annette Smith and John Doe", "Ann Smith"))
        self.assertFalse(visible_name_match("Playing XI: John Doe", "Ann Smith"))

    def test_official_xi_verifier_accepts_all_registered_board_domains(self):
        from verify_official_board_xi import valid_official_url
        for url in (
            "https://www.icc-cricket.com/news/example",
            "https://www.bcci.tv/articles/example",
            "https://www.ecb.co.uk/news/example",
            "https://www.pcb.com.pk/news/example",
            "https://cricket.co.za/news/example",
            "https://www.nzc.nz/news/example",
            "https://www.windiescricket.com/news/example",
            "https://www.tigercricket.com.bd/news/example",
            "https://srilankacricket.lk/news/example",
            "https://cricket.af/news/example",
            "https://www.cricketireland.ie/news/example",
            "https://www.kncb.nl/en/news/example",
            "https://www.hkcricket.org/news/example",
            "https://cricketnepal.org.np/news/example",
            "https://www.cricketmalaysia.com/news/example",
            "https://www.cricketnamibia.com/news/example",
            "https://www.cricketscotland.com/news/example",
            "https://www.emiratescricket.com/news/example",
            "https://usacricket.org/news/example",
            "https://www.ugandacricket.com/news/example",
        ):
            with self.subTest(url=url):
                self.assertTrue(valid_official_url(url))
        self.assertFalse(valid_official_url("https://notbcci.tv.example.com/fake"))
        self.assertFalse(valid_official_url("http://www.bcci.tv/insecure"))

    def test_all_collected_source_urls_are_preserved_and_host_matching_is_exact(self):
        from source_hub import _infer_provider
        data = self.sample()
        player = data["teams"][0]["players"][0]["recent_matches"][0]
        player["sources"] = [
            {"provider": "espncricinfo", "url": player["source"]},
            {"provider": "cricket_australia", "url": "https://apiv2.cricket.com.au/web/scorecard/123"},
        ]
        hub = build_hub(data)
        row = query_hub(hub, record_types=["player_appearance"], providers=["cricket_australia"])[0]
        self.assertEqual(set(row["source_providers"]), {"espncricinfo", "cricket_australia"})
        self.assertEqual(len(row["sources"]), 2)
        self.assertEqual(_infer_provider("https://notbcci.tv.example.com/fake"), "other")
        self.assertEqual(_infer_provider("https://bcci.tv.attacker.example/fake"), "other")
        self.assertEqual(_infer_provider("https://news.bcci.tv/article"), "bcci")


    def test_opencricket_profile_requires_exact_name_and_preserves_underlying_sources(self):
        profile = {
            "data": {
                "name": "Player One", "matches": 42, "career": {"T20": {"batting": {"runs": 900}, "bowling": {"wickets": 20}}},
                "recent_matches": [],
            },
            "meta": {"source": "Cricsheet", "source_url": "https://cricsheet.org/downloads/all_json.zip", "licence": "ODC-By 1.0"},
        }
        record = opencricket.profile_record("Player One", profile, "https://opencricketapi.com/v1/players/player_cs_abc")
        self.assertEqual(record["matches"], 42)
        self.assertEqual(record["career"]["T20"]["batting"]["runs"], 900)
        self.assertEqual({x["provider"] for x in record["sources"]}, {"opencricket", "cricsheet"})
        self.assertIsNone(opencricket.profile_record("Player Two", profile, "https://opencricketapi.com/v1/players/player_cs_abc"))

    def test_opencricket_search_requires_unique_exact_player_match(self):
        rows = [
            {"type": "player", "id": "player_cs_1", "name": "Player One"},
            {"type": "player", "id": "player_cs_2", "name": "Player One Jr"},
        ]
        self.assertEqual(opencricket.exact_player_id(rows, "Player One"), "player_cs_1")
        self.assertIsNone(opencricket.exact_player_id(rows + [rows[0]], "Player One"))

    def test_opencricket_collector_skips_ambiguous_names_and_stores_verified_profile(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-24"},
            "official_playing_xi": {
                "status": "confirmed",
                "target_match_key": "A|B|2026-12-24",
                "source": "https://www.bcci.tv/matches/example/scorecard",
                "source_type": "official_live_scorecard",
                "observed_at": "2026-12-24T09:00:00+00:00",
                "announced_at": None,
                "teams": {
                    "A": ["Player One","A2","A3","A4","A5","A6","A7","A8","A9","A10","A11"],
                    "B": ["B1","B2","B3","B4","B5","B6","B7","B8","B9","B10","B11"],
                },
            },
            "teams": [{"name": "A", "players": [{"name": "Player One"}]}],
        }
        calls = []
        def fake_get(path, key, params=None):
            calls.append((path, params))
            if path == "/search":
                return {"data": [{"type": "player", "id": "player_cs_1", "name": "Player One"}]}, {}, "search"
            return ({
                "data": {"name": "Player One", "matches": 1, "career": {"T20": {"batting": {}, "bowling": {}}}},
                "meta": {"source": "Cricsheet", "source_url": "https://cricsheet.org/", "licence": "ODC-By 1.0"},
            }, {}, "https://opencricketapi.com/v1/players/player_cs_1")
        with patch.object(opencricket.time, "sleep"):
            updated, errors = opencricket.collect(data, "test-key", max_players=1, get=fake_get)
        self.assertEqual(updated, 1)
        self.assertEqual(errors, [])
        self.assertEqual(len(calls), 2)
        self.assertIn("opencricket_profile", data["teams"][0]["players"][0])
        data["teams"][0]["players"][0]["opencricket_profile"] = {
            "career": {"T20": {"batting": {"runs": 900}, "bowling": {"wickets": 20}}},
            "matches": 42,
            "source_url": "https://opencricketapi.com/v1/players/player_cs_1",
            "sources": [
                {"provider": "opencricket", "url": "https://opencricketapi.com/v1/players/player_cs_1"},
                {"provider": "cricsheet", "url": "https://cricsheet.org/"},
            ],
        }
        indexed = query_hub(build_hub(data), record_types=["player_profile"], providers=["opencricket"])
        self.assertEqual(len(indexed), 1)
        self.assertEqual(indexed[0]["data"]["opencricket_career"]["T20"]["batting"]["runs"], 900)
        self.assertIn("cricsheet", indexed[0]["source_providers"])

    def test_official_league_collector_keeps_only_fixture_matched_structured_events(self):
        class FakePage:
            text = []
            jsonld = [{"@type": "SportsEvent", "name": "A vs B", "startDate": "2026-12-24",
                       "homeTeam": {"@type": "SportsTeam", "name": "A"},
                       "awayTeam": {"@type": "SportsTeam", "name": "B"},
                       "location": {"name": "Ground"}}]
        calls = []
        def fake_fetch(url):
            calls.append(url)
            return FakePage()
        data = {"target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-24"}}
        count, errors = official_leagues.collect(data, get=fake_fetch)
        self.assertEqual(count, 3)
        self.assertEqual(errors, [])
        self.assertTrue(all(row["verification_status"] == "official_page_structured_event"
                            for row in data["official_league_records"]))
        hub = build_hub(data)
        self.assertEqual(len(query_hub(hub, record_types=["fixture"], providers=["bbl"])), 1)
        self.assertEqual(query_hub(hub, record_types=["match"], providers=["bbl"]), [])

    def test_official_league_collector_does_not_invent_match_without_structured_data(self):
        class EmptyPage:
            text = ["A", "B", "Fixtures"]
            jsonld = []
        data = {"target_match": {"team_1": "A", "team_2": "B"}}
        count, errors = official_leagues.collect(data, get=lambda url: EmptyPage())
        self.assertEqual(count, 0)
        self.assertEqual(data["official_league_records"], [])
        self.assertEqual(data["official_league_sources_status"], "no_structured_fixture_data")

    def test_hub_does_not_mutate_legacy_section_payloads(self):
        data = self.sample()
        before = repr(data)
        build_hub(data)
        self.assertEqual(repr(data), before)


    def test_player_profile_can_be_queried_by_player_name(self):
        data = {"teams": [{"name": "A", "players": [{"name": "Player One", "opencricket_profile": {
            "career": {"T20": {"batting": {"runs": 900}, "bowling": {"wickets": 20}}},
            "matches": 42, "source_url": "https://opencricketapi.com/v1/players/player_cs_1",
            "sources": [{"provider": "opencricket", "url": "https://opencricketapi.com/v1/players/player_cs_1"}],
        }}]}]}
        rows = query_hub(build_hub(data), record_types=["player_profile"], player="Player One")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["data"]["opencricket_career"]["T20"]["batting"]["runs"], 900)


    def test_bbl_official_fixture_card_parser_matches_exact_teams_and_uses_match_centre(self):
        html = """
        <li><div class="o-match-card">
          <a href="https://www.cricket.com.au/matches/CA:40729/adelaide-strikers-men-sydney-thunder-men-kfc-bbl-16"
             aria-label="Adelaide Strikers Men versus Sydney Thunder Men. KFC BBL|16, Match 10. match starts on 23 December 2026 at 3:15 am your time."
             class="o-match-card__link">View Match Centre</a>
          <span class="o-match-card__match-details-location">Adelaide Oval<span>, Adelaide</span></span>
        </div></li>
        """
        class Page:
            raw = html
            jsonld = []
        rows = official_leagues.bbl_cards(Page(), {"adelaidestrikersmen", "sydneythundermen"})
        self.assertEqual(len(rows), 1)
        self.assertIn("CA:40729", rows[0]["source_url"])
        self.assertEqual(rows[0]["teams"], "Adelaide Strikers Men vs Sydney Thunder Men")
        self.assertEqual(rows[0]["date"], "23 December 2026")
        self.assertEqual(official_leagues.bbl_cards(Page(), {"adelaidestrikersmen", "brisbaneheatmen"}), [])


    def test_sa20_embedded_fixture_parser_matches_exact_teams_and_date(self):
        class Page:
            raw = r'''\\\"match_id\\\":\\\"243412\\\",\\\"comp_season\\\":\\\"2026/27\\\",\\\"start_date\\\":\\\"2027-01-17\\\",\\\"ground_name\\\":\\\"St George's Park\\\",\\\"team1_name\\\":\\\"Sunrisers Eastern Cape\\\",\\\"team2_name\\\":\\\"Pretoria Capitals\\\",\\\"match_status\\\":\\\"scheduled\\\"'''
        wanted = {official_leagues.norm("Sunrisers Eastern Cape"), official_leagues.norm("Pretoria Capitals")}
        rows = official_leagues.sa20_embedded_matches(Page(), wanted)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2027-01-17")
        self.assertEqual(rows[0]["venue"], "St George's Park")
        wrong = {official_leagues.norm("Sunrisers Eastern Cape"), official_leagues.norm("Paarl Royals")}
        self.assertEqual(official_leagues.sa20_embedded_matches(Page(), wrong), [])


    def test_team_form_gate_accepts_completed_prior_rows_without_match_schema(self):
        target = "2026-12-24"
        completed = {"date": "2026-12-20", "opponent": "B", "score": "160/5",
                     "opponent_score": "155/8", "result": "W"}
        self.assertTrue(is_completed_team_form_before_target(completed, target))
        self.assertFalse(is_completed_team_form_before_target(dict(completed, date=target), target))
        self.assertFalse(is_completed_team_form_before_target(dict(completed, date="2026-12-25"), target))
        self.assertFalse(is_completed_team_form_before_target(dict(completed, result="Scheduled"), target))
        self.assertFalse(is_completed_team_form_before_target(dict(completed, opponent_score=""), target))
        self.assertFalse(is_completed_team_form_before_target(dict(completed, date="bad-date"), target))

if __name__ == "__main__":
    unittest.main()


class OfficialLeagueFailureRetentionTests(unittest.TestCase):
    def test_all_official_endpoint_failures_retain_previous_records(self):
        previous = [{"record_type": "fixture", "teams": "A vs B", "date": "2026-12-24",
                     "source": "https://www.bigbash.com.au/matches/1"}]
        data = {"target_match": {"team_1": "A", "team_2": "B"},
                "official_league_records": previous}
        def fail(url):
            raise OSError("temporarily unavailable")
        count, errors = official_leagues.collect(data, get=fail)
        self.assertEqual(count, 1)
        self.assertEqual(len(errors), 3)
        self.assertEqual(data["official_league_records"], previous)
        self.assertEqual(data["official_league_sources_status"], "refresh_failed_retained_previous")

if __name__ == "__main__":
    unittest.main()
