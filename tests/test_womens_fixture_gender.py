import json
import unittest
from pathlib import Path

from scripts import fetch_match_squads as squad_loader
from scripts import fetch_team_last_5_cricsheet as team_form
from scripts.fetch_team_last_5_cricsheet import team_norm
from scripts import fetch_cricsheet_histories as histories
from scripts import fetch_cricbuzz_player_histories as cricbuzz
from scripts import fetch_fenstats_venue as fenstats
from scripts import google_it_bridge as bridge
from scripts import validate_research_ready as readiness
from scripts.venue_names import canonical_ground, target_match_gender


class WomensFixtureGenderRegressionTests(unittest.TestCase):
    TARGET = {
        "team_1": "Wellington Blaze", "team_2": "Otago Sparks",
        "date": "2027-01-02", "venue": "Cello Basin Reserve, Wellington",
        "format": "T20", "gender": "women",
        "competition": "Women's Super Smash 2026-27",
    }

    def test_explicit_fixture_gender_wins_over_team_names(self):
        self.assertEqual(target_match_gender(self.TARGET), "female")
        self.assertEqual(fenstats.target_gender(self.TARGET), "female")

    def test_existing_h2h_rows_require_fixture_gender_and_completed_result(self):
        from scripts.fetch_h2h_cricsheet import has_complete_h2h
        target = {
            "team_1": "Wellington Blaze", "team_2": "Otago Sparks",
            "date": "2027-01-02", "format": "T20", "gender": "women",
        }
        rows = [
            {
                "date": f"2026-12-{day:02d}", "teams": "Wellington Women vs Otago Women",
                "score": "140/5 (20.0) vs 141/4 (19.0)", "result": "Wellington Women won by 6 wickets",
                "source": "https://cricsheet.org/downloads/all_json.zip", "match_id": f"m{day}",
                "gender": "female", "format": "T20",
            }
            for day in range(1, 6)
        ]
        self.assertTrue(has_complete_h2h({"target_match": target, "h2h_last_5": rows}))
        self.assertFalse(has_complete_h2h({"target_match": target, "h2h_last_5": [dict(row, gender="male") for row in rows]}))
        self.assertFalse(has_complete_h2h({"target_match": target, "h2h_last_5": [dict(row, result="No result") for row in rows]}))

    def test_h2h_merge_keeps_female_rows_when_franchise_names_omit_gender(self):
        row = {
            "date": "2026-01-09", "teams": "Otago Women vs Wellington Women",
            "score": "143/7 (20.0) vs 147/4 (19.2)",
            "result": "Wellington Women won by 6 wickets",
            "source": "https://cricsheet.org/downloads/all_json.zip",
            "match_id": "women-h2h-1", "gender": "female", "format": "T20",
        }
        merged = histories.merge_h2h_rows(
            [row], [], ["Wellington Blaze", "Otago Sparks"], gender="female",
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["gender"], "female")

    def test_cricsheet_register_aliases_match_scorecard_names(self):
        player = {"name": "Published Name"}
        wanted, player_by_key, resolved = histories.build_wanted_players(
            [player],
            [{"identifier": "person-1", "name": "Canonical Name", "unique_name": "Canonical Name"}],
            [
                {"identifier": "person-1", "name": "Published Name"},
                {"identifier": "person-1", "name": "Scorecard Alias"},
            ],
        )
        self.assertEqual(resolved, 1)
        self.assertEqual(wanted, {histories.norm("Canonical Name"): "Published Name"})
        self.assertIn(histories.norm("Scorecard Alias"), player_by_key)
        self.assertIs(player_by_key[histories.norm("Scorecard Alias")], player)

    def test_cricbuzz_verified_profiles_are_available_without_fixture_match_url(self):
        profiles = cricbuzz.profile_map([])
        expected = {
            "meliekerr": ("11855", "melie-kerr"),
            "jesskerr": ("16557", "jess-kerr"),
            "rebeccaburns": ("35677", "rebecca-burns"),
            "antoniahamilton": ("36851", "antonia-hamilton"),
            "lauraharris": ("12047", "laura-harris"),
            "bellajames": ("1449049", "bella-james"),
        }
        for name, profile in expected.items():
            self.assertEqual(profiles[name], profile)

    def test_cricsheet_recent_result_filters_reject_dls_and_no_result(self):
        self.assertTrue(team_form.is_completed_result({"outcome": {"winner": "Wellington"}}))
        self.assertFalse(team_form.is_completed_result({"outcome": {"result": "no result"}}))
        self.assertFalse(team_form.is_completed_result({"outcome": {"winner": "Wellington", "method": "D/L"}}))
        self.assertFalse(team_form.is_completed_result({"outcome": {"winner": "Wellington", "method": "Duckworth-Lewis-Stern"}}))

    def test_cricsheet_same_ground_and_h2h_match_franchise_aliases(self):
        row = {
            "date": "2026-01-09", "teams": "Otago Women vs Wellington Women",
            "score": "143/7 (20.0) vs 147/4 (19.2)", "result": "Wellington Women won by 6 wickets",
            "venue": "Basin Reserve", "match_id": "sample-1", "source": "https://cricsheet.org/downloads/all_json.zip",
        }
        by_team = histories.build_same_ground_by_team([row], ["Wellington Blaze", "Otago Sparks"])
        self.assertEqual(len(by_team["Wellington Blaze"]), 1)
        self.assertEqual(len(by_team["Otago Sparks"]), 1)
        histories.TARGET_FORMAT = "T20"
        histories.TARGET_GENDER = "female"
        payload = {
            "info": {
                "dates": ["2026-01-09"], "match_type": "T20", "gender": "female",
                "teams": ["Otago Women", "Wellington Women"],
                "outcome": {"winner": "Wellington Women", "by": {"wickets": 6}},
            },
            "innings": [
                {"team": "Otago Women", "overs": [{"over": 0, "deliveries": [{"batter": "Player A", "bowler": "Player B", "runs": {"batter": 1, "total": 1}}]}]},
                {"team": "Wellington Women", "overs": [{"over": 0, "deliveries": [{"batter": "Player B", "bowler": "Player A", "runs": {"batter": 1, "total": 1}}]}]},
            ],
        }
        h2h = histories.parse_h2h_match(payload, "sample-1.json", "All Cricsheet matches (target format filtered)", "2027-01-02", ["Wellington Blaze", "Otago Sparks"])
        self.assertIsNotNone(h2h)
        self.assertEqual(h2h["gender"], "female")

    def test_super_smash_franchise_names_match_cricsheet_team_names(self):
        self.assertEqual(team_norm("Wellington Blaze"), team_norm("Wellington Women"))
        self.assertEqual(team_norm("Otago Sparks"), team_norm("Otago Women"))
        self.assertEqual(team_norm("Central Hinds"), team_norm("Central Districts Women"))
        self.assertEqual(team_norm("Northern Brave Women"), team_norm("Northern Districts Women"))
        self.assertEqual(team_norm("Canterbury Magicians"), team_norm("Canterbury Women"))
        self.assertEqual(team_norm("Auckland Hearts"), team_norm("Auckland Women"))

    def test_official_roster_bundle_verifies_all_37_players_from_official_pages(self):
        fixture_path = Path(__file__).resolve().parents[1] / "data" / "fixture.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        target = fixture["target_match"]
        bundle = json.loads(json.dumps(target["official_roster_bundle"]))
        # Disable the cached fallback for this test so the altered live page
        # cannot be rescued by the previously verified excerpt.
        bundle["sources"][0].pop("cached_evidence", None)
        expected = [target["team_1"], target["team_2"]]

        def fake_fetch(url):
            source = next(item for item in bundle["sources"] if item["url"] == url)
            text = " ".join(source["required_text"] + source["players"])
            return text, url

        rosters, evidence = squad_loader.verify_official_roster_bundle(
            bundle, target, expected, fetch_page=fake_fetch
        )
        self.assertEqual(len(rosters["Wellington Blaze"]), 19)
        self.assertEqual(len(rosters["Otago Sparks"]), 18)
        self.assertTrue(evidence["bundle_verified"])
        self.assertTrue(evidence["fixture_verified"])
        self.assertEqual(len(evidence["source_urls"]), 5)
        self.assertEqual(evidence["team_counts"], {"Wellington Blaze": 19, "Otago Sparks": 18})

    def test_official_roster_bundle_rejects_missing_player_evidence(self):
        fixture_path = Path(__file__).resolve().parents[1] / "data" / "fixture.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        target = fixture["target_match"]
        bundle = json.loads(json.dumps(target["official_roster_bundle"]))
        missing_player = bundle["teams"]["Wellington Blaze"][0]
        affected_sources = [
            item for item in bundle["sources"] if missing_player in item["players"]
        ]
        for item in affected_sources:
            item.pop("cached_evidence", None)
        expected = [target["team_1"], target["team_2"]]

        def fake_fetch(url):
            source = next(item for item in bundle["sources"] if item["url"] == url)
            names = [name for name in source["players"] if name != missing_player]
            return " ".join(source["required_text"] + names), url

        with self.assertRaises(SystemExit):
            squad_loader.verify_official_roster_bundle(
                bundle, target, expected, fetch_page=fake_fetch
            )

    def test_official_roster_bundle_rejects_another_fixture_key(self):
        fixture_path = Path(__file__).resolve().parents[1] / "data" / "fixture.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        target = fixture["target_match"]
        bundle = dict(target["official_roster_bundle"])
        bundle["fixture_key"] = "Another Team|Other Team|2027-01-02"
        with self.assertRaises(SystemExit):
            squad_loader.verify_official_roster_bundle(
                bundle, target, [target["team_1"], target["team_2"]],
                fetch_page=lambda url: ("irrelevant", url),
            )

    def test_cricsheet_venue_scorecard_builds_womens_ground_row(self):
        team_form.TARGET_FORMAT = "T20"
        team_form.TARGET_GENDER = "female"
        payload = {
            "info": {
                "dates": ["2026-01-09"], "match_type": "T20", "gender": "female",
                "teams": ["Otago Women", "Wellington Women"],
                "venue": "Basin Reserve",
                "event": {"name": "Women's Super Smash"},
                "outcome": {"winner": "Wellington Women", "by": {"wickets": 6}},
            },
            "innings": [
                {"team": "Otago Women", "overs": [{"over": 0, "deliveries": [
                    {"batter": "A", "bowler": "B", "runs": {"batter": 1, "total": 1}, "wickets": []}
                ]}]},
                {"team": "Wellington Women", "overs": [{"over": 0, "deliveries": [
                    {"batter": "B", "bowler": "A", "runs": {"batter": 2, "total": 2}, "wickets": []}
                ]}]},
            ],
        }
        parsed = team_form.parse_match(payload)
        row = team_form.build_venue_record(
            payload, parsed, team_form.ARCHIVE_URL, "match-123.json",
            "Cello Basin Reserve, Wellington", "2027-01-02",
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["gender"], "female")
        self.assertEqual(row["format"], "T20")
        self.assertEqual(row["teams"], "Otago Women vs Wellington Women")
        self.assertEqual(row["source_url"], team_form.ARCHIVE_URL)
        self.assertEqual(row["validation_status"], "verified")

    def test_cricsheet_venue_coverage_tracks_team_appearances_and_canonical_ground(self):
        team_form.TARGET_GENDER = "female"
        rows = []
        for day in range(1, 7):
            rows.append({
                "date": f"2026-01-{day:02d}",
                "teams": "Wellington Women vs Otago Women",
                "score": "150/5 (20.0) vs 140/8 (20.0)",
                "result": "Wellington Women won by 10 runs",
                "venue": "Basin Reserve", "format": "T20", "gender": "female",
                "source": team_form.ARCHIVE_URL, "source_url": team_form.ARCHIVE_URL,
                "match_id": f"match-{day}", "validation_status": "verified",
                "scorecard_verified": True,
            })
        data = {}
        team_form.apply_cricsheet_venue_panels(
            data, rows, ["Wellington Blaze", "Otago Sparks"],
            "Cello Basin Reserve, Wellington", "2027-01-02", team_form.ARCHIVE_URL,
        )
        self.assertEqual(len(data["venue_last_10_matches"]), 6)
        same = data["same_ground_last_5"]
        self.assertTrue(same["coverage_complete"])
        self.assertEqual(same["coverage_by_team"]["Wellington Blaze"], 5)
        self.assertEqual(len(same["by_team"]["Wellington Blaze"]), 5)
        self.assertEqual(len(same["by_team"]["Otago Sparks"]), 5)
        self.assertTrue(readiness.same_ground_venue_matches(
            "Basin Reserve", "Cello Basin Reserve, Wellington"
        ))

    def test_same_ground_validator_rejects_different_canonical_venue(self):
        self.assertFalse(readiness.same_ground_venue_matches(
            "Hagley Oval", "Cello Basin Reserve, Wellington"
        ))

    def test_cello_sponsor_name_normalizes_to_basin_reserve(self):
        self.assertEqual(canonical_ground("Cello Basin Reserve, Wellington"), "basin reserve")
        self.assertEqual(canonical_ground("Basin Reserve, Wellington"), "basin reserve")

    def test_cricsheet_team_form_accepts_womens_domestic_t20(self):
        team_form.TARGET_FORMAT = "T20"
        team_form.TARGET_GENDER = target_match_gender(self.TARGET)
        self.assertTrue(team_form.is_t20({"match_type": "T20", "gender": "female"}))
        self.assertFalse(team_form.is_t20({"match_type": "T20", "gender": "male"}))

    def test_player_history_keeps_domestic_womens_t20_as_t20(self):
        histories.TARGET_FORMAT = "T20"
        histories.TARGET_GENDER = target_match_gender(self.TARGET)
        self.assertTrue(histories.is_target_format({"match_type": "T20", "gender": "female"}))
        self.assertEqual(histories.canonical_t20_format("T20"), "T20")

    def test_google_scorecard_panels_accept_fixture_gender_not_hardcoded_mens(self):
        record = {
            "validation_status": "verified", "dls_applied": False,
            "match_format": "T20", "match_gender": "female",
            "match_date": "2026-12-20", "match_result": "Wellington won by 10 runs",
            "source_url": "https://www.espncricinfo.com/series/example/match/123/full-scorecard",
            "match_id": "123", "venue_name": "Basin Reserve",
            "innings": [
                {"team": "Wellington", "total_runs": 150, "wickets": 5, "legal_balls": 120},
                {"team": "Otago", "total_runs": 140, "wickets": 8, "legal_balls": 120},
            ],
        }
        self.assertIsNone(bridge._scorecard_panel_row(record, "male"))
        row = bridge._scorecard_panel_row(record, "female")
        self.assertIsNotNone(row)
        self.assertEqual(row["gender"], "female")

    def test_google_import_gate_accepts_only_target_womens_gender(self):
        identity = {"venue_id": "12345", "venue_slug": "basin-reserve-wellington"}
        base = {
            "validation_status": "verified", "venue_id": "12345",
            "venue_slug": "basin-reserve-wellington", "match_format": "T20",
            "match_gender": "female", "dls_applied": False,
            "source_url": "https://www.espncricinfo.com/series/example/match/123/full-scorecard",
            "source": "https://www.espncricinfo.com/series/example/match/123/full-scorecard",
            "match_result": "Wellington won by 10 runs", "match_date": "2026-12-20",
            "match_id": "123",
        }
        self.assertEqual(len(bridge._importable_records([base], identity, "2027-01-02", "female")), 1)
        self.assertEqual(bridge._importable_records([dict(base, match_gender="male")], identity, "2027-01-02", "female"), [])


if __name__ == "__main__":
    unittest.main()
