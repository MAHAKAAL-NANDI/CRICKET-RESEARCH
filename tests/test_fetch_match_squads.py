import json
import hashlib
from datetime import datetime, timezone
import sys
import tempfile
import types
import unittest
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

    def test_cricket_australia_live_preview_accepts_match_centre_link_and_h1_title(self):
        renegades = [
            "Will Sutherland", "Michael Archer", "Jonny Bairstow", "Michael Bracewell",
            "Josh Brown", "Harry Dixon", "Sam Elliott", "Jake Fraser-McGurk",
            "Matt Hennig", "Ben Manenti", "Harry Manenti", "Mustafizur Rahman",
            "Tom Rogers", "Callum Stow",
        ]
        sixers = [
            "Jack Edwards", "Sean Abbott", "Joel Davies", "Ollie Davies",
            "Ben Dwarshuis", "Bryce Jackson", "Chris Jordan", "Hayden Kerr",
            "Fergus O'Neill", "Josh Philippe", "Jake Scott", "Tim Seifert",
            "Lachy Shaw", "Jordan Silk",
        ]
        html = (
            "<html><head><title>The Surge | Big Bash Podcast</title></head><body>"
            "<h1>Melbourne Renegades v Sydney Sixers: match preview</h1>"
            '<a href="https://www.cricket.com.au/matches/CA:40737">Match Centre</a>'
            "KFC Big Bash League BBL|16 Match 19 MCG Melbourne Friday 1 January, 2027"
            "<blockquote><p><strong>Melbourne Renegades: </strong>" + ", ".join(["Will Sutherland (c)", *renegades[1:]]) + "</p></blockquote>"
            "<blockquote><p><strong>Sydney Sixers: </strong>" + ", ".join(["Jack Edwards (c)", *sixers[1:]]) + "</p></blockquote>"
            "</body></html>"
        )
        response = MagicMock()
        response.status = 200
        response.read.return_value = html.encode("utf-8")
        response.__enter__.return_value = response
        with patch.object(loader.urllib.request, "urlopen", return_value=response):
            squads, evidence = loader._fetch_cricket_australia_published_squads(
                "https://www.cricket.com.au/news/4629638/melbourne-renegades-sydney-sixers-big-bash-league-bbl16-match-preview",
                {
                    "cricket_australia_match_id": "40737",
                    "competition": "Big Bash League 2026-27 — 19th Match",
                    "date": "2027-01-01",
                    "venue": "Melbourne Cricket Ground, Melbourne",
                },
                ["Melbourne Renegades", "Sydney Sixers"],
            )
        self.assertEqual(squads["Melbourne Renegades"], renegades)
        self.assertEqual(squads["Sydney Sixers"], sixers)
        self.assertEqual(evidence["match_id"], "40737")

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

    def test_preserve_mode_keeps_configured_rosters_as_unverified_candidates_when_sources_fail(self):
        live_failure = (
            "Squad refresh: all live exact-fixture sources failed: "
            "Cricbuzz HTTP 403 | Cricket Australia HTTP 401"
        )
        with patch.object(loader, "fetch_live_published_squads",
                          side_effect=SystemExit(live_failure)):
            loader.main(preserve_published_squads=True)
        data = self.read_research()
        self.assertEqual([len(team["players"]) for team in data["teams"]], [12, 12])
        self.assertEqual(data["squad_source"]["status"], "configured_squad_candidate")
        self.assertFalse(data["squad_source"]["refresh_verified"])
        self.assertFalse(data["squad_source"]["snapshot_verified"])
        self.assertTrue(data["squad_source"]["live_evidence"]["configured_candidate"])
        self.assertEqual(data["published_squads"]["status"], "configured_squad_candidate")
        self.assertIn("HTTP 403", data["squad_source"]["live_refresh_error"])

    def test_configured_candidate_is_never_promoted_to_verified_squad_snapshot(self):
        live_failure = SystemExit("Cricbuzz HTTP 403")
        with patch.object(loader, "fetch_live_published_squads", side_effect=live_failure):
            loader.main(preserve_published_squads=True)
        data = self.read_research()
        self.assertNotEqual(data["squad_source"]["status"], "published_match_squads")
        self.assertFalse(data["squad_source"]["snapshot_verified"])
        self.assertFalse(data["squad_source"]["refresh_verified"])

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

    def test_active_fixture_per_team_sources_match_single_squad_page(self):
        fixture_path = Path(__file__).resolve().parents[1] / "data" / "fixture.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        source = fixture.get("squad_source")
        expected = [fixture["target_match"]["team_1"], fixture["target_match"]["team_2"]]
        self.assertTrue(source.startswith("https://"))
        self.assertEqual(
            {team: fixture.get("squad_sources", {}).get(team) for team in expected},
            {team: source for team in expected},
        )


    def test_fixture_title_team_separator_variants_and_order_are_validated(self):
        expected = ["Perth Scorchers", "Sydney Thunder"]
        for title in (
            "Perth Scorchers v Sydney Thunder: match preview",
            "Perth Scorchers vs Sydney Thunder: match preview",
            "Perth Scorchers vs. Sydney Thunder: match preview",
            "Perth Scorchers versus Sydney Thunder: match preview",
        ):
            with self.subTest(title=title):
                self.assertTrue(loader.title_matches_fixture_teams(title, expected))
        self.assertFalse(loader.title_matches_fixture_teams(
            "Sydney Thunder v Perth Scorchers: match preview", expected
        ))
        self.assertFalse(loader.title_matches_fixture_teams(
            "Perth Scorchers v Brisbane Heat: match preview", expected
        ))


if __name__ == "__main__":
    unittest.main()
