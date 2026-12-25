import json
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "validate_squad_preview", Path(__file__).resolve().parents[1] / "scripts" / "validate_squad_preview.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SquadPreviewValidationTests(unittest.TestCase):
    def sample(self):
        names = ["Team A", "Team B"]
        key = "Team A|Team B|2099-12-20"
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
                    "format": "T20",
                    "gender": "male",
                    "source": source,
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
                    "venue": "Ground, City", "format": "T20", "source": source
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
                "matches": [
                    {"date": f"2026-09-{i:02d}", "teams": f"Ground Side {i} vs Ground Opp {i}",
                     "score": f"{140+i}/5 vs {130+i}/8", "result": f"Ground Side {i} won by 10 runs",
                     "venue": "Ground, City", "format": "T20", "source": source}
                    for i in range(1, 6)
                ]
            }
        }

    def validate(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "research.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(MODULE, "DATA", path):
                MODULE.main()

    def test_accepts_domestic_one_day_history_as_odi_format(self):
        data = self.sample()
        record = data["teams"][1]["players"][0]["recent_matches"][0]
        record["format"] = "ODM"
        record["gender"] = "male"
        self.validate(data)

    def test_accepts_roster_preview_when_every_player_has_verified_history_coverage(self):
        self.validate(self.sample())

    def test_rejects_explicitly_deferred_histories_before_official_xi(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["recent_matches"] = []
                player["history_status"] = "pending_official_xi"
                player["history_checked_at"] = "2026-12-24T10:00:00+00:00"
                player["history_sources_checked"] = ["Deferred until official XI is confirmed"]
                player["history_verified_records"] = 0
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_retained_rows_when_preview_explicitly_defers_their_display(self):
        data = self.sample()
        for team in data["teams"]:
            for player in team["players"]:
                player["history_status"] = "pending_official_xi"
                player["history_checked_at"] = "2026-12-24T10:00:00+00:00"
                player["history_sources_checked"] = ["Deferred until official XI is confirmed"]
                player.pop("history_verified_records", None)
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_pending_history_without_explicit_deferral_source(self):
        data = self.sample()
        player = data["teams"][0]["players"][0]
        player["recent_matches"] = []
        player["history_status"] = "pending_official_xi"
        player["history_checked_at"] = "2026-12-24T10:00:00+00:00"
        player["history_sources_checked"] = ["Cricsheet match archives"]
        player["history_verified_records"] = 0
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_player_with_no_history_coverage_audit(self):
        data = self.sample()
        del data["teams"][1]["players"][7]["history_sources_checked"]
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_player_history_without_batting_or_bowling_figures(self):
        data = self.sample()
        data["teams"][0]["players"][4]["recent_matches"][0]["bowling"] = {}
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_player_history_without_https_source(self):
        data = self.sample()
        data["teams"][0]["players"][4]["recent_matches"][0]["source"] = "http://scores.example/match"
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_duplicate_history_match_ids(self):
        data = self.sample()
        player = data["teams"][0]["players"][4]
        duplicate = dict(player["recent_matches"][0])
        duplicate["date"] = "2026-10-01"
        player["recent_matches"].append(duplicate)
        player["history_verified_records"] = 2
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

    def test_accepts_exact_ground_history_across_multiple_formats(self):
        data = self.sample()
        formats = ["ODI", "T20I", "TEST", "T20", "WODI"] * 2
        for row, match_format in zip(data["venue_last_10_matches"], formats):
            row["format"] = match_format
        for row, match_format in zip(data["same_ground_last_5"]["matches"], formats):
            row["format"] = match_format
        self.validate(data)

    def test_rejects_missing_ground_profile_metrics(self):
        data = self.sample()
        data.pop("ground_stats")
        with self.assertRaises(SystemExit):
            self.validate(data)

    def test_rejects_ground_profile_metrics_that_disagree_with_last_ten(self):
        data = self.sample()
        data["ground_stats"]["highest_successful_chase"] = 999
        with self.assertRaises(SystemExit):
            self.validate(data)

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


if __name__ == "__main__":
    unittest.main()
