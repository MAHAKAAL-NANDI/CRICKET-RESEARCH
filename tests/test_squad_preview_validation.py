import json
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.update_player_history_ledger import fixture_key

SPEC = importlib.util.spec_from_file_location(
    "validate_squad_preview", Path(__file__).resolve().parents[1] / "scripts" / "validate_squad_preview.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SquadPreviewValidationTests(unittest.TestCase):
    def sample(self):
        names = ["Team A", "Team B"]
        key = "team a|team b|2099-12-20|ground, city|20:00 ist|t20"
        source = "https://scores.example/match"

        def form_rows(team, prefix):
            return [
                {"date": f"2026-12-{i:02d}", "opponent": f"{prefix}{i}", "score": "150/5",
                 "opponent_score": "140/8", "result": f"{team} won by 10 runs", "source": source}
                for i in range(1, 6)
            ]

        def player(name, index):
            return {
                "name": name,
                "batting": {"runs": 12},
                "bowling": {"wickets": 1},
                "history_required_records": 10,
                "history_verified_records": 10,
                "history_status": "complete_last_10",
                "history_checked_at": "2026-12-24T10:00:00+00:00",
                "history_sources_checked": ["Cricsheet match archives"],
                "recent_matches": [{
                    "match_id": f"match-{index}-{record_index}",
                    "date": f"2026-11-{record_index:02d}",
                    "opponent": f"Opponent {record_index}",
                    "format": "T20",
                    "gender": "male",
                    "source": source, "source_url": source,
                    "source_name": "Example scorecard source",
                    "match_date": f"2026-11-{record_index:02d}",
                    "fetched_at": "2026-11-30T10:00:00Z",
                    "batting": {"runs": 12, "balls": 10},
                    "bowling": {"overs": "2", "wickets": 1},
                } for record_index in range(1, 11)],
            }

        return {
            "target_match": {
                "team_1": names[0], "team_2": names[1], "date": "2099-12-20", "time": "20:00 IST", "venue": "Ground, City",
                "format": "T20", "ilt20_roster_urls": ["https://www.ilt20.ae/team/team-a/", "https://www.ilt20.ae/team/team-b/"]
            },
            "official_playing_xi": {"status": "pending"},
            "squad_source": {
                "source": "https://www.ilt20.ae/",
                "status": "published_squad", "fixture_key": key,
                "note": "Official season roster pages only; not a match-specific squad announcement or playing XI."
            },
            "teams": [{"name": n, "players": [
                player(f"{n} Player {i}", f"{n}-{i}") for i in range(23)
            ]} for n in names],
            "h2h_last_5": [
                {"date": f"2026-11-{i:02d}", "teams": "Team A vs Team B", "score": f"{140+i}/5 vs {130+i}/8",
                 "result": "Team A won by 10 runs", "source": source} for i in range(1, 6)
            ],
            "venue_last_10_matches": [
                {
                    "date": f"2026-10-{i:02d}", "teams": f"Side {i} vs Opp {i}",
                    "score": (f"{130+i}/5 vs {150+i}/6" if i % 2 else f"{150+i}/5 vs {130+i}/8"),
                    "result": (f"Opp {i} won by 5 wickets" if i % 2 else f"Side {i} won by 10 runs"),
                    "venue": "Ground, City", "format": "T20", "gender": "male", "source": source
                } for i in range(1, 11)
            ],
            "ground_stats": {
                "sample_size": 10, "average_first_innings": 145.5,
                "average_second_innings": 145.5, "highest_innings": 160,
                "lowest_completed_innings": 131, "highest_successful_chase": 159,
                "lowest_successful_defence": 152
            },
            "team_last_5": {n: form_rows(n, "Opponent ") for n in names},
            "same_ground_last_5": {
                "verified": True,
                "coverage_complete": True,
                "coverage_source_url": "https://www.espncricinfo.com/records/ground/team-match-results/example",
                "coverage_by_team": {"Team A": 5, "Team B": 5},
                "by_team": {
                    team: [
                        {"date": f"2026-09-{i:02d}", "team": team,
                         "opponent": f"Ground Opp {team[-1]} {i}",
                         "teams": f"{team} vs Ground Opp {team[-1]} {i}",
                         "score": f"{140+i}/5 vs {130+i}/8",
                         "result": f"{team} won by 10 runs",
                         "venue": "Ground, City", "format": "T20", "gender": "male", "source": source}
                        for i in range(1, 6)
                    ] for team in names
                }
            }
        }

    def validate(self, data):
        # Build the fixture-bound recovery ledger that production writes before
        # either report validator is allowed to run.
        target = data.get("target_match") or {}
        key = fixture_key(data)
        counts = {"COMPLETE": 0, "AUDITED_SHORT_CAREER": 0, "INCOMPLETE": 0,
                  "RETRY_REQUIRED": 0, "IDENTITY_UNVERIFIED": 0}
        total = 0
        for team in data.get("teams") or []:
            for player in team.get("players") or []:
                total += 1
                records = player.get("recent_matches") or []
                if len(records) == 10 and player.get("history_status") == "complete_last_10":
                    status = "COMPLETE"
                elif len(records) < 10 and player.get("history_status") in {
                    "complete_career_under_10", "no_prior_appearances_confirmed"
                }:
                    status = "AUDITED_SHORT_CAREER"
                else:
                    status = "INCOMPLETE"
                player["history_recovery"] = {
                    "target_match_key": key, "status": status,
                    "verified_records": len(records), "required_records": 10,
                    "sources_checked": list(player.get("history_sources_checked") or []),
                    "provider_failures": {}, "attempt_count": 1,
                    "last_checked_at": player.get("history_checked_at") or "2099-01-01T00:00:00+00:00",
                    "next_action": "none" if status == "COMPLETE" else "discover_and_verify_additional_scorecards",
                }
                counts[status] += 1
        data["player_history_ledger"] = {
            "target_match_key": key, "published_squad_player_count": total,
            "status_counts": counts,
            "complete": total > 0 and counts["INCOMPLETE"] == 0,
            "checked_at": "2099-01-01T00:00:00+00:00",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "research.json"
            fixture_path = Path(tmp) / "fixture.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            fixture_path.write_text(json.dumps({"target_match": target}), encoding="utf-8")
            with patch.object(MODULE, "DATA", path), patch.object(MODULE, "FIXTURE", fixture_path):
                MODULE.main()

    def test_rejects_player_history_missing_row_level_provenance(self):
        cases = {
            "source_name": ("source_name",),
            "match_date": ("match_date", "date"),
            "fetched_at": ("fetched_at",),
            "source_url": ("source_url", "source"),
        }
        for missing_field, fields in cases.items():
            with self.subTest(missing_field=missing_field):
                data = self.sample()
                record = data["teams"][0]["players"][0]["recent_matches"][0]
                for field in fields:
                    record.pop(field, None)
                with self.assertRaises(SystemExit):
                    self.validate(data)

    def test_rejects_player_histories_bound_to_a_different_fixture(self):
        data = self.sample()
        with tempfile.TemporaryDirectory() as tmp:
            fixture_path = Path(tmp) / "fixture.json"
            fixture_path.write_text(json.dumps({
                "target_match": {
                    "team_1": "Wellington Blaze", "team_2": "Otago Sparks",
                    "date": "2027-01-02", "time": "05:00 IST",
                    "venue": "Cello Basin Reserve, Wellington", "format": "T20",
                }
            }), encoding="utf-8")
            valid, reason = MODULE.validate_fixture_match_binding(data, fixture_path)
        self.assertFalse(valid)
        self.assertIn("stale or different fixture", reason)

    def test_rejects_unsupported_player_history_format(self):
        data = self.sample()
        record = data["teams"][1]["players"][0]["recent_matches"][0]
        record["format"] = "ODM"
        record["gender"] = "male"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_accepts_test_and_one_day_history_for_t20_fixture(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["recent_matches"][0]["format"] = "TEST"
                player["recent_matches"][1]["format"] = "ODI"
        self.validate(data)

    def test_accepts_first_class_list_a_and_t10_history_for_t20_fixture(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["recent_matches"][0]["format"] = "FC"
                player["recent_matches"][1]["format"] = "LIST A"
                player["recent_matches"][2]["format"] = "T10"
        self.validate(data)

    def test_rejects_roster_preview_when_player_histories_are_deferred(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["recent_matches"] = []
                player["history_status"] = "pending_official_xi"
                player["history_verified_records"] = 0
                player.pop("history_sources_checked", None)
                player.pop("history_checked_at", None)
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_rejects_pre_xi_preview_without_player_histories(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["recent_matches"] = []
                player["history_status"] = "pending_official_xi"
                player["history_verified_records"] = 0
                player.pop("history_sources_checked", None)
                player.pop("history_checked_at", None)
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_rejects_pre_xi_preview_with_partial_history(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["recent_matches"] = []
                player["history_status"] = "pending_official_xi"
                player["history_verified_records"] = 0
                player.pop("history_sources_checked", None)
                player.pop("history_checked_at", None)
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_rejects_pre_xi_preview_with_zero_histories(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["recent_matches"] = []
                player["history_status"] = "pending_official_xi"
                player["history_verified_records"] = 0
                player.pop("history_sources_checked", None)
                player.pop("history_checked_at", None)
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_accepts_gender_tagged_t20i_history_for_womens_fixture(self):
        data = self.sample()
        data["target_match"]["format"] = "T20I"
        data["target_match"]["gender"] = "female"
        for team in data["teams"]:
            for player in team["players"]:
                for record in player["recent_matches"]:
                    record["format"] = "T20I"
                    record["gender"] = "female"
        for row in data["venue_last_10_matches"]:
            row["gender"] = "female"
        for rows in data["same_ground_last_5"]["by_team"].values():
            for row in rows:
                row["gender"] = "female"
        self.validate(data)

    def test_rejects_generic_t20i_history_without_gender_tag_for_womens_fixture(self):
        data = self.sample()
        data["target_match"]["format"] = "T20I"
        data["target_match"]["gender"] = "female"
        for team in data["teams"]:
            for player in team["players"]:
                for record in player["recent_matches"]:
                    record["format"] = "T20I"
                    record.pop("gender", None)
        for row in data["venue_last_10_matches"]:
            row["gender"] = "female"
        for rows in data["same_ground_last_5"]["by_team"].values():
            for row in rows:
                row["gender"] = "female"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_accepts_zero_appearance_player_only_with_two_source_audit(self):
        data = self.sample()
        player = data["teams"][0]["players"][0]
        player["recent_matches"] = []
        player["history_verified_records"] = 0
        player["history_status"] = "no_prior_appearances_confirmed"
        player["history_no_appearances_evidence"] = [
            {"source_url":"https://www.cricket.com.au/players/example","source_name":"Official board",
             "player_name":player["name"],"career_t20_appearances":0,"match_ids":[],
             "finding":"No senior T20 appearances recorded","content_sha256":"a"*64,
             "retrieved_at":"2026-12-29T10:00:00Z"},
            {"source_url":"https://www.espncricinfo.com/cricketers/example","source_name":"Independent archive",
             "player_name":player["name"],"career_t20_appearances":0,"match_ids":[],
             "finding":"No T20 scorecards found; no senior T20 appearances","content_sha256":"b"*64,
             "retrieved_at":"2026-12-29T10:01:00Z"},
        ]
        self.validate(data)

    def test_accepts_full_histories_for_every_published_squad_member(self):
        self.validate(self.sample())

    def test_accepts_full_histories_when_fixture_format_is_mens_t20(self):
        data = self.sample()
        data["target_match"]["format"] = "Men's T20"
        self.validate(data)
    def test_rejects_missing_history_audit_before_official_xi(self):
        data = self.sample()
        data["teams"][0]["players"][0].pop("history_sources_checked")
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_rejects_player_without_history_coverage_audit_before_official_xi(self):
        data = self.sample()
        data["teams"][0]["players"][0].pop("history_career_coverage", None)
        data["teams"][0]["players"][0]["history_status"] = "complete_career_under_10"
        data["teams"][0]["players"][0]["recent_matches"] = data["teams"][0]["players"][0]["recent_matches"][:2]
        data["teams"][0]["players"][0]["history_verified_records"] = 2
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_rejects_blank_opponent_in_player_history_before_official_xi(self):
        data = self.sample()
        data["teams"][0]["players"][0]["recent_matches"][0]["opponent"] = ""
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_incomplete_history_figures_before_official_xi(self):
        data = self.sample()
        data["teams"][0]["players"][0]["recent_matches"][0]["batting"] = {}
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_rejects_history_without_https_source_before_official_xi(self):
        data = self.sample()
        record = data["teams"][0]["players"][0]["recent_matches"][0]
        record["source"] = "http://scores.example/match"
        record["source_url"] = "http://scores.example/match"
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_rejects_duplicate_history_ids_before_official_xi(self):
        data = self.sample()
        data["teams"][0]["players"][0]["recent_matches"][1]["match_id"] = data["teams"][0]["players"][0]["recent_matches"][0]["match_id"]
        with self.assertRaises(SystemExit):
            self.validate(data)
    def test_rejects_preview_after_official_xi_confirmation(self):
        data = self.sample()
        data["official_playing_xi"] = {"status": "confirmed"}
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_fixture_key_mismatch(self):
        data = self.sample()
        data["squad_source"]["fixture_key"] = "Wrong|Fixture|2099-12-20"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_non_https_roster_sources(self):
        data = self.sample()
        data["target_match"]["ilt20_roster_urls"][0] = "http://www.ilt20.ae/team/team-a/"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_duplicate_names(self):
        data = self.sample()
        data["teams"][0]["players"][1]["name"] = data["teams"][0]["players"][0]["name"]
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_head_to_head_for_different_teams(self):
        data = self.sample()
        data["h2h_last_5"][0]["teams"] = "Team A vs Team C"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_venue_records_from_another_ground(self):
        data = self.sample()
        data["venue_last_10_matches"][0]["venue"] = "Other Ground"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_non_t20_or_womens_ground_history(self):
        data = self.sample()
        formats = ["ODI", "T20I", "TEST", "T20", "WT20"] * 2
        for row, match_format in zip(data["venue_last_10_matches"], formats):
            row["format"] = match_format
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_accepts_womens_venue_and_same_ground_rows_for_womens_fixture(self):
        data = self.sample()
        data["target_match"]["gender"] = "female"
        for row in data["venue_last_10_matches"]:
            row["gender"] = "female"
        for rows in data["same_ground_last_5"]["by_team"].values():
            for row in rows:
                row["gender"] = "female"
        MODULE.validate_sections(
            data, ["Team A", "Team B"], "2099-12-20", "Ground, City", "T20"
        )

    def test_rejects_mens_venue_rows_for_womens_fixture(self):
        data = self.sample()
        data["target_match"]["gender"] = "female"
        with self.assertRaises(SystemExit):
            MODULE.validate_sections(
                data, ["Team A", "Team B"], "2099-12-20", "Ground, City", "T20"
            )

    def test_derives_ground_profile_metrics_when_not_precomputed(self):
        data = self.sample()
        data.pop("ground_stats")
        self.validate(data)

    def test_rejects_ground_profile_metrics_that_disagree_with_last_ten(self):
        data = self.sample()
        data["ground_stats"]["highest_successful_chase"] = 999
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_accepts_scorecard_notation_for_ground_highs_and_chases(self):
        data = self.sample()
        data["ground_stats"]["highest_innings"] = "160/3"
        data["ground_stats"]["highest_successful_chase"] = "159/5"
        data["ground_stats"]["lowest_successful_defence"] = "152/6"
        ok, reason = MODULE.validate_ground_stats(data["venue_last_10_matches"], data["ground_stats"])
        self.assertTrue(ok, reason)

    def test_rejects_missing_head_to_head_section(self):
        data = self.sample()
        data["h2h_last_5"] = []
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_missing_venue_sample(self):
        data = self.sample()
        data["venue_last_10_matches"].pop()
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_venue_sample_without_any_completed_match(self):
        data = self.sample()
        for row in data["venue_last_10_matches"]:
            row["result"] = "No result"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_missing_team_overall_form(self):
        data = self.sample()
        data["team_last_5"]["Team B"].pop()
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_unverified_same_ground_section(self):
        data = self.sample()
        data["same_ground_last_5"]["verified"] = False
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_audited_shorter_same_ground_history_when_fewer_than_five_exist(self):
        data = self.sample()
        same = data["same_ground_last_5"]
        same["coverage_complete"] = True
        same["coverage_source_url"] = "https://www.espncricinfo.com/records/ground/team-match-results/example"
        same["coverage_by_team"] = {"Team A": 5, "Team B": 3}
        same["by_team"]["Team B"] = same["by_team"]["Team B"][:3]
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_accepts_audited_complete_same_ground_history_with_only_three_eligible_matches(self):
        data = self.sample()
        same = data["same_ground_last_5"]
        same["coverage_complete"] = True
        same["coverage_source_url"] = "https://statz.ai/cricket/grounds/manuka-oval/t20"
        same["coverage_by_team"] = {"Team A": 5, "Team B": 3}
        same["coverage_index"] = {
            "complete": True,
            "team_appearances_before_fixture": {"Team A": 5, "Team B": 3},
        }
        same["by_team"]["Team B"] = same["by_team"]["Team B"][:3]
        self.validate(data)

    def test_rejects_missing_same_ground_panel_for_either_team(self):
        data = self.sample()
        same = data["same_ground_last_5"]
        same["coverage_by_team"]["Team B"] = 0
        same["by_team"]["Team B"] = []
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_four_same_ground_records_even_when_audit_claims_five(self):
        data = self.sample()
        same = data["same_ground_last_5"]
        same["by_team"]["Team B"] = same["by_team"]["Team B"][:4]
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_shorter_same_ground_history_without_exhaustive_source_audit(self):
        data = self.sample()
        same = data["same_ground_last_5"]
        same["coverage_complete"] = True
        same["coverage_source_url"] = ""
        same["coverage_by_team"] = {"Team A": 5, "Team B": 3}
        same["by_team"]["Team B"] = same["by_team"]["Team B"][:3]
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_wrong_gender_player_history(self):
        data = self.sample()
        data["teams"][0]["players"][0]["recent_matches"][0]["gender"] = "female"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_unlabelled_gender_venue_record(self):
        data = self.sample()
        data["venue_last_10_matches"][0].pop("gender")
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_dls_venue_record(self):
        data = self.sample()
        data["venue_last_10_matches"][0]["result"] = "Team won by 5 wickets (DLS method)"
        with self.assertRaises(SystemExit):
            self.validate(data)


if __name__ == "__main__":
    unittest.main()
