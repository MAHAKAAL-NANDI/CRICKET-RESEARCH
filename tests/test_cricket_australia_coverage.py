import unittest

from scripts.fetch_cricket_australia_histories import (
    KNOWN_MENS_T20_COMPETITIONS,
    MAX_SCORECARDS_PER_RUN,
    annotate_coverage,
    history_coverage_satisfied,
    is_supported_mens_t20_competition,
    merge,
)


def record(index):
    return {
        "date": f"2024-01-{index + 1:02d}",
        "opponent": f"Opponent {index}",
        "venue": f"Ground {index}",
        "match_id": f"match-{index}",
        "source": f"https://example.com/scorecard/{index}",
        "batting": {"runs": 0},
        "bowling": {"status": "did_not_bowl"},
    }


class AnnotateCoverageTests(unittest.TestCase):
    def test_official_scorecard_scan_has_a_bounded_default(self):
        self.assertEqual(MAX_SCORECARDS_PER_RUN, 120)

    def test_official_top_end_t20_series_is_a_supported_mens_competition(self):
        self.assertEqual(KNOWN_MENS_T20_COMPETITIONS["4708"], "Study NT Top End T20 Series 2026")
        self.assertTrue(is_supported_mens_t20_competition("Study NT Top End T20 Series"))
        self.assertFalse(is_supported_mens_t20_competition("Women's Top End T20 Series"))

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
            "history_career_coverage": {
                "career_t20_appearances": 0,
                "verified_match_records": 0,
                "coverage_complete": True,
                "evidence": [
                    {"source_url": "https://archive.nzc.nz/Players/example.html",
                     "source_name": "NZC official career archive", "finding": "No T20 career listed."},
                    {"source_url": "https://cricsheet.org/downloads/all_json.zip",
                     "source_name": "Cricsheet men's T20 archive", "finding": "No T20 appearances found."},
                ],
            },
        }
        annotate_coverage(self.make_data(player), "2026-12-25T00:00:00Z")
        self.assertEqual(player["history_status"], "no_prior_appearances_confirmed")
        self.assertTrue(history_coverage_satisfied(player))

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


    def test_history_coverage_requires_ten_sourced_records(self):
        self.assertFalse(history_coverage_satisfied({"recent_matches": [record(i) for i in range(9)]}))
        self.assertTrue(history_coverage_satisfied({"recent_matches": [record(i) for i in range(10)]}))

    def test_history_coverage_accepts_audited_short_career(self):
        self.assertTrue(history_coverage_satisfied({
            "history_status": "complete_career_under_10",
            "recent_matches": [record(1), record(2)],
            "history_career_coverage": {
                "career_t20_appearances": 2,
                "verified_match_records": 2,
                "coverage_complete": True,
                "evidence": [{"source_url": "https://archive.nzc.nz/a"},
                             {"source_url": "https://cricsheet.org/downloads/all_json.zip"}],
            },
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


if __name__ == "__main__":
    unittest.main()
