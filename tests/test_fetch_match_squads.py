import json
import hashlib
from datetime import datetime, timezone
import sys
import tempfile
import types
import unittest
from urllib.error import HTTPError
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import fetch_match_squads as loader


class FetchMatchSquadsOrderingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.fixture_path = root / "fixture.json"
        self.research_path = root / "research.json"
        self.team_names = ["Perth Scorchers", "Sydney Thunder"]
        self.squads = {
            team: [f"{team} Player {i}" for i in range(12)]
            for team in self.team_names
        }
        self.xi = {
            team: names[:11]
            for team, names in self.squads.items()
        }
        self.fixture_path.write_text(json.dumps({
            "target_match": {
                "team_1": self.team_names[0],
                "team_2": self.team_names[1],
                "date": "2099-12-30",
                "cricbuzz_match_id": "209912",
                "competition": "Big Bash League 2099 — 17th Match",
                "venue": "Perth Stadium, Perth, Australia",
            },
            "squad_source": "https://www.cricbuzz.com/cricket-match-squads/209912/test",
            "squad_sources": {
                team: "https://www.cricbuzz.com/cricket-match-squads/209912/test"
                for team in self.team_names
            },
            "squads": self.squads,
            "player_roles": {},
        }), encoding="utf-8")
        self.research_path.write_text(json.dumps({
            "target_match": {
                "team_1": self.team_names[0],
                "team_2": self.team_names[1],
                "date": "2099-12-30",
            },
            "official_playing_xi": {
                "status": "confirmed",
                "source": "https://board.example/scorecard",
                "announced_at": "2099-12-30T08:00:00Z",
                "teams": self.xi,
            },
            "teams": [],
        }), encoding="utf-8")
        self.xi_validator = types.SimpleNamespace(
            validate_official_xi=lambda data: (True, "verified exact-fixture XIs")
        )
        self.patches = patch.multiple(
            loader,
            DATA=self.research_path,
            FIXTURE=self.fixture_path,
        )
        self.patches.start()
        self.addCleanup(self.patches.stop)

    def run_loader(self, apply_verified_xi=False, preserve_published_squads=False, valid=True):
        validator = types.SimpleNamespace(
            validate_official_xi=lambda data: (valid, "verified" if valid else "pending")
        )
        live = {team: list(names) for team, names in self.squads.items()}
        evidence = {"provider": "Cricbuzz", "source_url": "https://www.cricbuzz.com/cricket-match-squads/209912/test", "page_title": "Test Squads", "fetched_at": "2099-12-30T08:00:00+00:00", "team_counts": {team: len(names) for team, names in live.items()}}
        with patch.dict(sys.modules, {"xi_validation": validator}), patch.object(loader, "fetch_live_published_squads", return_value=(live, evidence)) as fetch:
            loader.main(apply_verified_xi=apply_verified_xi, preserve_published_squads=preserve_published_squads)
            fetch.assert_called_once()

    def read_research(self):
        return json.loads(self.research_path.read_text(encoding="utf-8"))


    def test_live_parser_extracts_both_rosters_from_match_page(self):
        columns = []
        for team_index in range(2):
            cards = "".join(
                f'<a href="/profiles/{team_index * 100 + i + 1}/player-{i}"><div><span>{self.team_names[team_index]} Player {i}</span><div class="text-cbTxtSec text-xs">Batter</div></div></a>'
                for i in range(12)
            )
            columns.append(f'<div class="w-1/2">{cards}</div>')
        # Cricbuzz serves duplicate responsive (desktop/mobile) copies.
        columns.extend(list(columns))
        html = (
            "<html><head><title>Perth Scorchers vs Sydney Thunder, 17th Match, "
            "Big Bash League 2099 - Squads</title></head><body>"
            "Perth Stadium, Perth " + "".join(columns) + "</body></html>"
        )
        response = MagicMock()
        response.status = 200
        response.read.return_value = html.encode("utf-8")
        response.__enter__.return_value = response
        with patch.object(loader.urllib.request, "urlopen", return_value=response):
            squads, evidence = loader.fetch_live_published_squads(
                "https://www.cricbuzz.com/cricket-match-squads/209912/test",
                {"cricbuzz_match_id": "209912",
                 "competition": "Big Bash League 2099 — 17th Match",
                 "venue": "Perth Stadium, Perth, Australia"},
                self.team_names,
            )
        self.assertEqual(len(squads[self.team_names[0]]), 12)
        self.assertEqual(len(squads[self.team_names[1]]), 12)
        self.assertEqual(evidence["provider"], "Cricbuzz")

    def test_cricket_australia_article_parser_extracts_exact_match_squads(self):
        perth = [f"Scorchers Player {i}" for i in range(14)]
        thunder = [f"Thunder Player {i}" for i in range(14)]
        html = (
            "<html><head><title>Perth Scorchers v Sydney Thunder: match preview</title></head><body>"
            "CRICKET_MATCH_40735 Match #17 KFC BBL|16 Wednesday 30 Decemeber 2026 Optus Stadium Perth "
            "<blockquote><p><strong>Perth Scorchers: </strong>" + ", ".join(perth) + "</p></blockquote>"
            "<blockquote><p><strong>Sydney Thunder: </strong>" + ", ".join(thunder) + "</p></blockquote>"
            "</body></html>"
        )
        response = MagicMock()
        response.status = 200
        response.read.return_value = html.encode("utf-8")
        response.__enter__.return_value = response
        with patch.object(loader.urllib.request, "urlopen", return_value=response):
            squads, evidence = loader.fetch_live_published_squads(
                "https://www.cricket.com.au/news/4628918/test-preview",
                {
                    "cricket_australia_match_id": "40735",
                    "competition": "Big Bash League 2026/27 — 17th Match",
                    "date": "2026-12-30",
                    "venue": "Perth Stadium (Optus Stadium), Perth, Australia",
                },
                self.team_names,
            )
        self.assertEqual(squads[self.team_names[0]], perth)
        self.assertEqual(squads[self.team_names[1]], thunder)
        self.assertEqual(evidence["provider"], "Cricket Australia")
        self.assertEqual(evidence["match_id"], "40735")

    def test_cricket_australia_exact_match_article_survives_editorial_date_typo(self):
        strikers = [
            "Lachlan Bangs", "Mark Chapman", "Mackenzie Harvey", "Nathan McAndrew",
            "Harry Nielsen", "Mitch Perry", "Lloyd Pope", "Haris Rauf",
            "Jason Sangha", "Liam Scott", "Matt Short", "Ben Stokes",
            "Tom Straker", "Jerrssis Wadia",
        ]
        stars = [
            "Peter Siddle", "Finn Allen", "Austin Anlezark", "Liam Blackford",
            "Hilton Cartwright", "Liam Hatcher", "Blake Macdonald", "Glenn Maxwell",
            "Hamish McKenzie", "Craig Overton", "Jamie Overton", "Tom Rogers",
            "Matt Spoors", "Mac Wright",
        ]
        html = (
            "<html><head><title>Adelaide Strikers v Melbourne Stars: match preview</title></head><body>"
            "CRICKET_MATCH_40736 Match #18 KFC BBL|16 Adelaide Oval Adelaide "
            "<p><strong>When:</strong> Thursday 31 January. First ball at 6:45pm ACST</p>"
            "<blockquote><p><strong>Adelaide Strikers: </strong>" + ", ".join(strikers) + "</p></blockquote>"
            "<blockquote><p><strong>Melbourne Stars: </strong>" + ", ".join(stars) + "</p></blockquote>"
            "</body></html>"
        )
        response = MagicMock()
        response.status = 200
        response.read.return_value = html.encode("utf-8")
        response.__enter__.return_value = response
        with patch.object(loader.urllib.request, "urlopen", return_value=response):
            squads, evidence = loader._fetch_cricket_australia_published_squads(
                "https://www.cricket.com.au/news/4629211/test-preview",
                {
                    "cricket_australia_match_id": "40736",
                    "competition": "Big Bash League 2026-27",
                    "date": "2026-12-31",
                    "venue": "Adelaide Oval, Adelaide",
                },
                ["Adelaide Strikers", "Melbourne Stars"],
            )
        self.assertEqual(squads["Adelaide Strikers"], strikers)
        self.assertEqual(squads["Melbourne Stars"], stars)
        self.assertEqual(evidence["match_id"], "40736")
        self.assertTrue(evidence["article_date_conflict"])
        self.assertIn("31 January", evidence["article_date_text"])

    def test_verified_xi_does_not_trim_squads_before_history_collection(self):
        self.run_loader(preserve_published_squads=True)
        data = self.read_research()
        self.assertEqual([len(team["players"]) for team in data["teams"]], [12, 12])
        self.assertEqual(data["squad_source"]["status"], "published_match_squads")
        self.assertEqual(
            [player["name"] for player in data["teams"][0]["players"]],
            self.squads[self.team_names[0]],
        )

    def test_explicit_post_collection_filter_keeps_history_for_confirmed_xi(self):
        self.run_loader(preserve_published_squads=True)
        data = self.read_research()
        for team in data["teams"]:
            for player in team["players"]:
                player["history_status"] = "complete_last_10"
                player["history_verified_records"] = 10
                player["recent_matches"] = [{"match_id": player["name"] + "-match-1"}]
        self.research_path.write_text(json.dumps(data), encoding="utf-8")

        self.run_loader(apply_verified_xi=True)
        filtered = self.read_research()
        self.assertEqual([len(team["players"]) for team in filtered["teams"]], [11, 11])
        self.assertEqual(filtered["squad_source"]["status"], "official_playing_xi")
        for team in filtered["teams"]:
            self.assertTrue(all(player["history_status"] == "complete_last_10"
                                for player in team["players"]))
            self.assertTrue(all(player["recent_matches"] for player in team["players"]))
        self.assertNotIn(
            self.squads[self.team_names[0]][-1],
            [player["name"] for player in filtered["teams"][0]["players"]],
        )

    def test_legacy_default_still_trims_verified_xi_for_setup1_compatibility(self):
        self.run_loader()
        data = self.read_research()
        self.assertEqual([len(team["players"]) for team in data["teams"]], [11, 11])
        self.assertEqual(data["squad_source"]["status"], "official_playing_xi")

    def test_explicit_filter_refuses_unverified_xi(self):
        with self.assertRaises(SystemExit):
            self.run_loader(apply_verified_xi=True, valid=False)



    def test_nzc_match_centre_extracts_exact_fixture_player_pools(self):
        blaze = ["Ellyse Perry", "Melie Kerr", "Tahlia Wilson", "Jess Kerr", "Jess McFadyen",
                 "Georgia Plimmer", "Rebecca Burns", "Xara Jetly", "Nicole Baird", "Antonia Hamilton",
                 "Natasha Codyre", "Jess Simmons", "Rachel Bryant", "Sam Mackinder", "Hannah Francis",
                 "Isy Parry", "Isla McKenzie", "Neha Ramanathan", "Anvi Verma"]
        sparks = ["Suzie Bates", "Laura Harris", "Hannah Darlington", "PJ Watkins", "Eden Carson",
                  "Polly Inglis", "Bella James", "Emma Black", "Anna Browning", "Louisa Kotkamp",
                  "Saffron Wilson", "Chloe Deerness", "Anika Todd", "Harriett Cuttance",
                  "Hannah O'Connor", "Abby Fookes", "Georgie McEwan", "Gemma Burleigh"]
        html = ("<div><div>Wellington Blaze</div>" +
                "".join(f"<div><div>{name}</div></div>" for name in blaze) +
                "<div>Sparks</div>" +
                "".join(f"<div><div>{name}</div></div>" for name in sparks) +
                "<div>Match Info</div><div>Super Smash Women</div>"
                "<div>Cello Basin Reserve, Wellington</div><div>Fri</div><div>1</div>"
                "<div>Jan</div><div>2027</div><div>Teams will be announced at the toss.</div></div>")
        response = MagicMock()
        response.status = 200
        response.read.return_value = html.encode("utf-8")
        response.__enter__.return_value = response
        target = {
            "nzc_match_id": "b8a83ea7-6bb7-44e7-aaf5-1ea15a50faa0",
            "date": "2027-01-02", "local_time": "12:30 NZDT",
            "local_timezone": "Pacific/Auckland",
            "competition": "Women's Super Smash 2026-27",
            "venue": "Cello Basin Reserve, Wellington",
        }
        url = "https://scoring.nzc.nz/match/" + target["nzc_match_id"]
        rate_limited = HTTPError(url, 429, "Too Many Requests", {"Retry-After": "0"}, None)
        with patch.object(loader.urllib.request, "urlopen", side_effect=[rate_limited, response]) as open_url, \
             patch.object(loader.time, "sleep") as sleep:
            squads, evidence = loader._fetch_nzc_match_centre_squads(
                url, target, ["Wellington Blaze", "Otago Sparks"]
            )
        self.assertEqual(open_url.call_count, 2)
        sleep.assert_called_once()
        self.assertEqual(squads["Wellington Blaze"], blaze)
        self.assertEqual(squads["Otago Sparks"], sparks)
        self.assertEqual(evidence["provider"], "New Zealand Cricket (NZC)")
        self.assertEqual(evidence["source_fixture_date"], "2027-01-01")
        self.assertEqual(evidence["playing_xi_status"], "not_announced")


    def test_nzc_match_centre_falls_back_to_jina_reader_after_direct_429(self):
        blaze = ["Ellyse Perry", "Melie Kerr", "Tahlia Wilson", "Jess Kerr", "Jess McFadyen",
                 "Georgia Plimmer", "Rebecca Burns", "Xara Jetly", "Nicole Baird", "Antonia Hamilton",
                 "Natasha Codyre", "Jess Simmons", "Rachel Bryant", "Sam Mackinder", "Hannah Francis",
                 "Isy Parry", "Isla McKenzie", "Neha Ramanathan", "Anvi Verma"]
        sparks = ["Suzie Bates", "Laura Harris", "Hannah Darlington", "PJ Watkins", "Eden Carson",
                  "Polly Inglis", "Bella James", "Emma Black", "Anna Browning", "Louisa Kotkamp",
                  "Saffron Wilson", "Chloe Deerness", "Anika Todd", "Harriett Cuttance",
                  "Hannah O'Connor", "Abby Fookes", "Georgie McEwan", "Gemma Burleigh"]
        match_id = "b8a83ea7-6bb7-44e7-aaf5-1ea15a50faa0"
        source_url = "https://scoring.nzc.nz/match/" + match_id
        lines = [
            "Title: Super Smash Women Round 3", "",
            "URL Source: " + source_url, "",
            "Final URL: " + source_url, "",
            "Markdown Content:", "Super Smash Women, Round 3",
            "Cello Basin Reserve, Wellington", "Fri 1 Jan 2027",
            "Toss", "Teams will be announced at the toss.",
            "Squads Recent Matches", "![Image 7: Team Flag 2934]", "Wellington Blaze",
        ]
        for index, name in enumerate(blaze, 8):
            lines.extend([f"![Image {index}: {name}]", "", name, ""])
        lines.extend(["![Image 27: Team Flag 2933]", "Sparks"])
        for index, name in enumerate(sparks, 28):
            alt = "Hannah Darlington" if name == "Laura Harris" else name
            lines.extend([f"![Image {index}: {alt}]", "", name, ""])
        lines.extend(["Match Info", "Competition", "Super Smash Women",
                      "Venue", "Cello Basin Reserve, Wellington",
                      "Date", "Fri 1 Jan 2027", "Toss",
                      "Teams will be announced at the toss."])
        reader_text = "\n".join(lines)
        reader_response = MagicMock()
        reader_response.status = 200
        reader_response.read.return_value = reader_text.encode("utf-8")
        reader_response.__enter__.return_value = reader_response
        target = {
            "nzc_match_id": match_id, "date": "2027-01-02",
            "local_time": "12:30 NZDT", "local_timezone": "Pacific/Auckland",
            "competition": "Women's Super Smash 2026-27",
            "venue": "Cello Basin Reserve, Wellington",
        }
        direct_errors = [
            HTTPError(source_url, 429, "Too Many Requests", {"Retry-After": "0"}, None)
            for _ in range(4)
        ]
        with patch.object(loader.urllib.request, "urlopen", side_effect=direct_errors + [reader_response]) as open_url, patch.object(loader.time, "sleep"):
            squads, evidence = loader._fetch_nzc_match_centre_squads(
                source_url, target, ["Wellington Blaze", "Otago Sparks"]
            )
        self.assertEqual(open_url.call_count, 5)
        self.assertEqual(squads["Wellington Blaze"], blaze)
        self.assertEqual(squads["Otago Sparks"], sparks)
        self.assertEqual(evidence["source_url"], source_url)
        self.assertEqual(evidence["transport_url"],
                         "https://r.jina.ai/https://scoring.nzc.nz/match/" + match_id)
        self.assertIn("Jina Reader", evidence["transport_provider"])

    def test_nzc_match_centre_rejects_wrong_fixture_id(self):
        target = {
            "nzc_match_id": "b8a83ea7-6bb7-44e7-aaf5-1ea15a50faa0",
            "date": "2027-01-02", "local_time": "12:30 NZDT",
            "local_timezone": "Pacific/Auckland",
            "competition": "Women's Super Smash 2026-27",
            "venue": "Cello Basin Reserve, Wellington",
        }
        with self.assertRaisesRegex(SystemExit, "does not match the configured official fixture ID"):
            loader._fetch_nzc_match_centre_squads(
                "https://scoring.nzc.nz/match/00000000-0000-0000-0000-000000000000",
                target, ["Wellington Blaze", "Otago Sparks"]
            )

    def test_primary_squad_source_failure_uses_verified_live_cricbuzz_fallback(self):
        fallback = "https://www.cricbuzz.com/cricket-match-squads/209912/test"
        expected_squads = {team: list(names) for team, names in self.squads.items()}
        evidence = {"provider": "Cricbuzz", "source_url": fallback}
        with patch.object(loader, "_fetch_cricket_australia_published_squads",
                          side_effect=SystemExit("HTTP 401")) as primary, \
             patch.object(loader, "_fetch_cricbuzz_published_squads",
                          return_value=(expected_squads, evidence)) as backup:
            squads, actual_evidence = loader.fetch_live_published_squads(
                "https://www.cricket.com.au/news/123/test",
                {"cricket_australia_match_id": "40735",
                 "cricbuzz_match_id": "209912",
                 "cricbuzz_squad_url": fallback,
                 "competition": "Big Bash League 2099 — 17th Match",
                 "venue": "Perth Stadium, Perth, Australia"},
                self.team_names,
            )
        primary.assert_called_once()
        backup.assert_called_once()
        self.assertEqual(squads, expected_squads)
        self.assertEqual(actual_evidence["provider"], "Cricbuzz")

    def test_verified_exact_fixture_snapshot_is_used_only_in_preserve_mode(self):
        fixture = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        source = "https://www.cricket.com.au/news/40735/test-preview"
        fixture["squad_source"] = source
        fixture["squad_sources"] = {team: source for team in self.team_names}
        fixture["target_match"]["cricket_australia_match_id"] = "40735"
        excerpt = (
            "Who: Perth Scorchers v Sydney Thunder\\n"
            "What: Match #17, KFC BBL|2099\\n"
            "Where: Perth Stadium, Perth\\n"
            "When: Wednesday 30 December 2099\\n"
            + self.team_names[0] + ": " + ", ".join(self.squads[self.team_names[0]]) + "\\n"
            + self.team_names[1] + ": " + ", ".join(self.squads[self.team_names[1]])
        )
        fixture["squad_snapshot"] = {
            "status": "verified", "fixture_key": "Perth Scorchers|Sydney Thunder|2099-12-30",
            "source_url": source, "source_title": "Perth Scorchers v Sydney Thunder: match preview",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "provider_match_ids": {"cricket_australia": "40735", "cricbuzz": "209912"},
            "teams": self.squads, "source_excerpt": excerpt,
            "source_sha256": hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
        }
        self.fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
        with patch.object(loader, "fetch_live_published_squads",
                          side_effect=SystemExit("CA 401; Cricbuzz 403")) as live:
            with self.assertRaisesRegex(SystemExit, "CA 401; Cricbuzz 403"):
                loader.main(preserve_published_squads=False)
            loader.main(preserve_published_squads=True)
        self.assertEqual(live.call_count, 2)
        data = self.read_research()
        self.assertEqual([len(team["players"]) for team in data["teams"]], [12, 12])
        self.assertTrue(data["squad_source"]["snapshot_verified"])
        self.assertFalse(data["squad_source"]["refresh_verified"])
        self.assertEqual(data["squad_source"]["live_evidence"]["provider"], "Cricket Australia official snapshot")

    def test_snapshot_with_wrong_provider_match_id_is_rejected(self):
        fixture = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        source = "https://www.cricket.com.au/news/40735/test-preview"
        fixture["squad_source"] = source
        fixture["squad_sources"] = {team: source for team in self.team_names}
        fixture["target_match"]["cricket_australia_match_id"] = "40735"
        excerpt = (
            "Who: Perth Scorchers v Sydney Thunder\\nWhat: Match 17\\n"
            "Where: Perth Stadium, Perth\\nWhen: Wednesday 30 December 2099\\n"
            + self.team_names[0] + ": " + ", ".join(self.squads[self.team_names[0]]) + "\\n"
            + self.team_names[1] + ": " + ", ".join(self.squads[self.team_names[1]])
        )
        fixture["squad_snapshot"] = {
            "status": "verified", "fixture_key": "Perth Scorchers|Sydney Thunder|2099-12-30",
            "source_url": source, "source_title": "Perth Scorchers v Sydney Thunder: match preview",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "provider_match_ids": {"cricket_australia": "wrong-id", "cricbuzz": "209912"},
            "teams": self.squads, "source_excerpt": excerpt,
            "source_sha256": hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
        }
        with self.assertRaisesRegex(SystemExit, "provider match IDs"):
            loader.load_verified_fixture_squad_snapshot(fixture, fixture["target_match"],
                                                        self.team_names, SystemExit("blocked"))

    def test_preserve_mode_reports_live_source_failures_when_snapshot_is_absent(self):
        live_failure = (
            "Squad refresh: all live exact-fixture sources failed: "
            "Cricbuzz HTTP 403 | Cricket Australia HTTP 401"
        )
        with patch.object(loader, "fetch_live_published_squads",
                          side_effect=SystemExit(live_failure)):
            with self.assertRaisesRegex(
                SystemExit,
                r"no verified official snapshot exists.*Cricbuzz HTTP 403.*Cricket Australia HTTP 401",
            ):
                loader.main(preserve_published_squads=True)

    def test_squad_refresh_never_uses_cached_names_when_all_live_sources_fail(self):
        with patch.object(loader, "_fetch_cricket_australia_published_squads",
                          side_effect=SystemExit("HTTP 401")), \
             patch.object(loader, "_fetch_cricbuzz_published_squads",
                          side_effect=SystemExit("HTTP 403")):
            with self.assertRaisesRegex(SystemExit, "all live exact-fixture sources failed"):
                loader.fetch_live_published_squads(
                    "https://www.cricket.com.au/news/123/test",
                    {"cricket_australia_match_id": "40735",
                     "cricbuzz_match_id": "209912",
                     "cricbuzz_squad_url": "https://www.cricbuzz.com/cricket-match-squads/209912/test"},
                    self.team_names,
                )


    def test_main_reads_fallback_sources_nested_under_target_match(self):
        fallback = "https://www.cricket.com.au/news/4629211/test-preview"
        fixture = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        fixture["target_match"]["squad_fallback_sources"] = [fallback]
        self.fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
        live = {team: list(names) for team, names in self.squads.items()}
        evidence = {
            "provider": "Cricbuzz",
            "source_url": fixture["squad_source"],
            "page_title": "Perth Scorchers vs Sydney Thunder Squads",
            "fetched_at": "2099-12-30T08:00:00+00:00",
            "team_counts": {team: len(names) for team, names in live.items()},
        }
        with patch.object(loader, "fetch_live_published_squads",
                          return_value=(live, evidence)) as fetch:
            loader.main(preserve_published_squads=True)
        passed_target = fetch.call_args.args[1]
        self.assertEqual(passed_target["squad_fallback_sources"], [fallback])

    def test_configured_role_without_evidence_is_not_marked_verified(self):
        fixture = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        fixture["player_roles"] = {
            self.team_names[0]: {"Batter": [self.squads[self.team_names[0]][0]]},
            self.team_names[1]: {},
        }
        self.fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
        self.run_loader(preserve_published_squads=True)
        data = self.read_research()
        player = data["teams"][0]["players"][0]
        self.assertEqual(player["role"], "Unverified")
        self.assertFalse(player["role_verified"])
        self.assertEqual(player["role_category"], "Batsman")
        self.assertIsNone(player["role_source_url"])

    def test_official_team_site_articles_extract_both_published_squads(self):
        thunder = (
            "<html><head><title>Thunder squad confirmed for Perth Scorchers match</title></head><body>"
            "Saturday, January 2 | Perth Scorchers | ENGIE Stadium | Sydney "
            "Sydney Thunder squad v Perth Scorchers "
            "David Warner (C) (31) Wes Agar (8) Tom Andrews (54) Cameron Bancroft (1) "
            "James Bazley (11) Sam Billings (7) Trent Boult (18) Hugo Burdon (29) "
            "Lockie Ferguson (69) Matt Gilkes (22) Chris Green (93) Aidan O'Connor (46) "
            "Daniel Sams (95) Tanveer Sangha (14) INS: James Bazley (11) OUTS: Will Bosisto (16)"
            "</body></html>"
        )
        scorchers = (
            "<html><head><title>Scorchers eye Thunder redemption</title></head><body>"
            "Saturday 2 January. First ball 4:15PM AWST. ENGIE Stadium, Sydney. "
            "Perth Scorchers 14-player squad for the clash with Sydney Thunder: "
            "Ashton Turner ©, Ashton Agar, Mahli Beardman, Cooper Connolly, Zak Crawley (England), "
            "Joel Curtis, Aneurin Donald (England), Albert Esterhuysen, Aaron Hardie, "
            "Calvin Harrison (England), Will Malajczuk, Mitch Marsh, Lance Morris, Joel Paris "
            "IN: Joel Paris OUT: Jhye Richardson"
            "</body></html>"
        )
        def response(html):
            result = MagicMock()
            result.status = 200
            result.read.return_value = html.encode("utf-8")
            result.__enter__.return_value = result
            return result
        with patch.object(loader.urllib.request, "urlopen",
                          side_effect=[response(thunder), response(scorchers)]):
            thunder_names, thunder_evidence = loader._fetch_official_team_site_squad(
                "https://www.sydneythunder.com.au/news/4629908/test",
                {"date": "2027-01-02", "venue": "ENGIE Stadium (Sydney Showground Stadium), Sydney"},
                "Sydney Thunder", "Perth Scorchers",
            )
            scorcher_names, scorcher_evidence = loader._fetch_official_team_site_squad(
                "https://www.perthscorchers.com.au/news/4629930/test",
                {"date": "2027-01-02", "venue": "ENGIE Stadium (Sydney Showground Stadium), Sydney"},
                "Perth Scorchers", "Sydney Thunder",
            )
        self.assertEqual(len(thunder_names), 14)
        self.assertEqual(thunder_names[0], "David Warner")
        self.assertEqual(len(scorcher_names), 14)
        self.assertIn("Calvin Harrison", scorcher_names)
        self.assertIn("Mitch Marsh", scorcher_names)
        self.assertEqual(thunder_evidence["provider"], "Official team website")
        self.assertEqual(scorcher_evidence["provider"], "Official team website")

    def test_official_team_site_uses_exact_url_verified_reader_after_401(self):
        url = "https://www.sydneythunder.com.au/news/4629908/test"
        names = (
            "David Warner (C) (31) Wes Agar (8) Tom Andrews (54) Cameron Bancroft (1) "
            "James Bazley (11) Sam Billings (7) Trent Boult (18) Hugo Burdon (29) "
            "Lockie Ferguson (69) Matt Gilkes (22) Chris Green (93) Aidan O'Connor (46) "
            "Daniel Sams (95) Tanveer Sangha (14)"
        )
        reader_text = (
            f"URL Source: {url}\\n"
            "Title: Thunder squad confirmed for Perth Scorchers match\\n"
            "Saturday, January 2 | Perth Scorchers | ENGIE Stadium | Sydney\\n"
            f"Sydney Thunder squad v Perth Scorchers {names} INS: James Bazley OUTS: Will Bosisto"
        )
        reader_response = MagicMock()
        reader_response.status = 200
        reader_response.read.return_value = reader_text.encode("utf-8")
        reader_response.__enter__.return_value = reader_response
        denied = HTTPError(url, 401, "Unauthorized", {}, None)
        with patch.object(loader.urllib.request, "urlopen",
                          side_effect=[denied, reader_response]) as mocked:
            result, evidence = loader._fetch_official_team_site_squad(
                url,
                {"date": "2027-01-02", "venue": "ENGIE Stadium (Sydney Showground Stadium), Sydney"},
                "Sydney Thunder", "Perth Scorchers",
            )
        self.assertEqual(len(result), 14)
        self.assertEqual(result[0], "David Warner")
        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(evidence["source_url"], url)
        self.assertIn("Jina Reader", evidence["transport_provider"])

    def test_main_uses_independent_team_sources_without_merging_rosters(self):
        fixture = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        fixture["squad_sources"] = {
            "Perth Scorchers": "https://www.perthscorchers.com.au/news/4629930/test",
            "Sydney Thunder": "https://www.sydneythunder.com.au/news/4629908/test",
        }
        self.fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
        evidence = {
            "provider": "Official team website", "fetched_at": "2099-12-30T08:00:00+00:00",
            "team_count": 14,
        }
        with patch.dict(sys.modules, {"xi_validation": self.xi_validator}), \
             patch.object(loader, "_fetch_official_team_site_squad",
                          side_effect=[(self.squads["Perth Scorchers"], evidence),
                                       (self.squads["Sydney Thunder"], evidence)]) as fetch:
            loader.main(preserve_published_squads=True)
        self.assertEqual(fetch.call_count, 2)
        data = self.read_research()
        self.assertEqual([len(team["players"]) for team in data["teams"]], [12, 12])
        self.assertEqual(data["squad_source"]["live_evidence"]["provider"], "Official team websites")

    def test_active_fixture_has_independent_official_team_sources_and_full_squads(self):
        fixture_path = Path(__file__).resolve().parents[1] / "data" / "fixture.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        target = fixture["target_match"]
        self.assertEqual((target["team_1"], target["team_2"]), ("Sydney Thunder", "Perth Scorchers"))
        self.assertEqual(target["cricket_australia_match_id"], "40739")
        self.assertEqual(len(fixture["squads"]["Sydney Thunder"]), 14)
        self.assertEqual(len(fixture["squads"]["Perth Scorchers"]), 14)
        self.assertTrue(fixture["squad_sources"]["Sydney Thunder"].startswith("https://www.sydneythunder.com.au/"))
        self.assertTrue(fixture["squad_sources"]["Perth Scorchers"].startswith("https://www.perthscorchers.com.au/"))


if __name__ == "__main__":
    unittest.main()
