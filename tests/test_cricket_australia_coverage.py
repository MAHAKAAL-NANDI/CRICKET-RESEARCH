import unittest

from scripts.history_verification import build_verification, verify_record, verify_record

from scripts.fetch_cricket_australia_histories import (
    KNOWN_MENS_T20_COMPETITIONS,
    annotate_coverage,
    history_coverage_satisfied,
    is_supported_mens_t20_competition,
    merge,
    parse,
)


def record(index):
    day = f"2024-01-{index + 1:02d}"
    source = f"https://apiv2.cricket.com.au/web/views/scorecard?fixtureId={index}"
    row = {
        "date": day, "match_date": day, "opponent": f"Opponent {index}",
        "venue": f"Ground {index}", "format": "T20", "gender": "male",
        "player_name": "Example Player", "match_id": f"ca_fixture_{index}",
        "source": source, "source_url": source,
        "source_name": "Cricket Australia official scorecard",
        "fetched_at": "2026-12-25T00:00:00+00:00",
        "batting": {"runs": 0}, "bowling": {"status": "did_not_bowl"},
    }
    row["verification"] = build_verification(
        "cricket_australia", source, f"scorecard-{index}".encode(),
        row["fetched_at"], row, "Example Player",
    )
    return row


class AnnotateCoverageTests(unittest.TestCase):
    def test_official_top_end_t20_series_is_a_supported_mens_competition(self):
        self.assertEqual(KNOWN_MENS_T20_COMPETITIONS["4708"], "Study NT Top End T20 Series 2026")
        self.assertTrue(is_supported_mens_t20_competition("Study NT Top End T20 Series"))
        self.assertFalse(is_supported_mens_t20_competition("Women's Top End T20 Series"))

    def test_accepts_other_mens_t20_leagues_for_historical_career_search(self):
        for label in ("Indian Premier League", "Pakistan Super League",
                      "SA20", "Vitality Blast", "Caribbean Premier League"):
            with self.subTest(label=label):
                self.assertTrue(is_supported_mens_t20_competition(label))

    def test_rejects_womens_and_hundred_competitions(self):
        for label in ("Women's Big Bash League", "Women's Premier League",
                      "The Hundred"):
            with self.subTest(label=label):
                self.assertFalse(is_supported_mens_t20_competition(label))

    def make_data(self, player):
        return {
            "cricsheet_history_version": 1,
            "cricket_australia_player_history_version": 2,
            "teams": [{"players": [player]}, {"players": []}],
        }

    def test_preserves_audited_short_career_status_for_partial_source_scan(self):
        player = {
            "name": "Example Player",
            "recent_matches": [record(1), record(2)],
            "history_status": "complete_career_under_10",
            "history_career_coverage": {
                "career_t20_appearances": 2,
                "verified_match_records": 2,
                "coverage_complete": True,
                "evidence": [{"source_url": "https://cricket.com.au/a"},
                             {"source_url": "https://espncricinfo.com/b"}],
            },
        }
        annotate_coverage(self.make_data(player), "2026-12-25T00:00:00Z")
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertEqual(player["history_verified_records"], 2)

    def test_preserves_audited_zero_appearance_status_when_no_rows_exist(self):
        player = {
            "name": "Example Player",
            "recent_matches": [],
            "history_status": "no_prior_appearances_confirmed",
            "history_no_appearances_evidence": [
                {"source_url": "https://cricket.com.au/a"},
                {"source_url": "https://espncricinfo.com/b"},
            ],
        }
        annotate_coverage(self.make_data(player), "2026-12-25T00:00:00Z")
        self.assertEqual(player["history_status"], "no_prior_appearances_confirmed")

    def test_does_not_preserve_zero_appearance_status_when_records_exist(self):
        player = {
            "name": "Example Player",
            "recent_matches": [record(1)],
            "history_status": "no_prior_appearances_confirmed",
        }
        annotate_coverage(self.make_data(player), "2026-12-25T00:00:00Z")
        self.assertEqual(player["history_status"], "partial_verified_history")

    def test_merges_provider_opponent_gender_suffix_aliases(self):
        player = {
            "name": "Example Player",
            "recent_matches": [{
                "date": "2023-12-31",
                "opponent": "Adelaide Strikers",
                "venue": "Adelaide Oval",
                "match_id": "cricsheet-1",
                "source": "https://cricsheet.org/scorecard/1",
                "sources": ["https://cricsheet.org/scorecard/1"],
                "batting": {"status": "did_not_bat"},
                "bowling": {"wickets": 1},
            }],
        }
        merge(player, [{
            "date": "2023-12-31",
            "opponent": "Adelaide Strikers Men",
            "venue": "Adelaide Oval, Adelaide",
            "match_id": "ca_fixture_17711",
            "source": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=17711",
            "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 1},
        }])
        self.assertEqual(len(player["recent_matches"]), 1)
        self.assertIn(
            "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=17711",
            player["recent_matches"][0]["sources"],
        )


    def test_does_not_collapse_distinct_t20_formats_on_same_date_and_opponent(self):
        player = {
            "name": "Example Player",
            "recent_matches": [
                {**record(0), "date": "2024-01-01", "opponent": "Opponent",
                 "format": "T20", "match_id": "t20-match"},
                {**record(1), "date": "2024-01-01", "opponent": "Opponent",
                 "format": "T20I", "match_id": "t20i-match"},
            ],
        }
        merge(player, [])
        self.assertEqual(len(player["recent_matches"]), 2)
        self.assertEqual(
            {row["format"] for row in player["recent_matches"]},
            {"T20", "T20I"},
        )

    def test_ca_merge_prioritizes_verified_rows_before_ten_record_limit(self):
        player = {"name": "Example Player", "recent_matches": [record(i) for i in range(10)]}
        newer_unverified = [
            {
                "date": f"2026-12-{i + 1:02d}", "opponent": f"Unverified Opponent {i}",
                "format": "T20", "gender": "male", "match_id": f"unverified-{i}",
                "source": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=90000",
                "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"},
            }
            for i in range(10)
        ]
        merge(player, newer_unverified)
        self.assertEqual(len(player["recent_matches"]), 10)
        self.assertTrue(all(verify_record(row, "Example Player")[0] for row in player["recent_matches"]))

    def test_history_coverage_requires_ten_sourced_records(self):
        self.assertFalse(history_coverage_satisfied({"recent_matches": [record(i) for i in range(9)]}))
        self.assertTrue(history_coverage_satisfied({"recent_matches": [record(i) for i in range(10)]}))

    def test_history_coverage_accepts_audited_short_career(self):
        self.assertTrue(history_coverage_satisfied({
            "history_status": "complete_career_under_10",
            "history_career_coverage": {"coverage_complete": True},
        }))

    def test_history_coverage_rejects_unverified_short_career(self):
        self.assertFalse(history_coverage_satisfied({
            "history_status": "complete_career_under_10",
            "history_career_coverage": {"coverage_complete": False},
        }))

    def test_ten_verified_records_set_complete_last_ten(self):
        player = {
            "name": "Example Player",
            "recent_matches": [record(i) for i in range(10)],
            "history_status": "complete_career_under_10",
        }
        annotate_coverage(self.make_data(player), "2026-12-25T00:00:00Z")
        self.assertEqual(player["history_status"], "complete_last_10")

    def test_cricket_australia_t20_scorecards_include_explicit_male_gender(self):
        fixture = {
            "id": "12345",
            "startDateTime": "2024-01-01T10:00:00Z",
            "homeTeamId": 1,
            "awayTeamId": 2,
            "homeTeam": {"displayName": "Team A"},
            "awayTeam": {"displayName": "Team B"},
            "innings": [{
                "battingTeamId": "1",
                "bowlingTeamId": "2",
                "batsmen": [{"batsmanId": 11, "runsScored": 10, "ballsFaced": 5}],
                "bowlers": [],
            }],
        }
        card = {
            "fixture": fixture,
            "players": [{"id": 11, "displayName": "Example Player", "teamId": 1}],
        }
        rows = parse(fixture, card, {"example player": "Example Player"}, "2024-02-01")
        self.assertIn("example player", rows)
        self.assertEqual(rows["example player"]["format"], "T20")
        self.assertEqual(rows["example player"]["gender"], "male")


if __name__ == "__main__":
    unittest.main()
