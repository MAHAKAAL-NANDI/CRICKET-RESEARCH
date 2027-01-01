import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "fetch_fenstats_venue", Path(__file__).resolve().parents[1] / "scripts" / "fetch_fenstats_venue.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FenStatsVenueTests(unittest.TestCase):
    def test_same_ground_history_is_five_latest_per_team(self):
        rows = [
            {"date":f"2025-01-{i:02d}", "teams":teams, "score":"150/5 vs 140/8"}
            for i, teams in enumerate(
                ["Team A vs X", "Team B vs Y", "Team A vs Z", "Team B vs Q",
                 "Team A vs R", "Team B vs S", "Team A vs T", "Team B vs U",
                 "Team A vs V", "Team B vs W"], 1
            )
        ]
        by_team = MODULE.build_same_ground_by_team(rows, ["Team A", "Team B"])
        self.assertEqual(len(by_team["Team A"]), 5)
        self.assertEqual(len(by_team["Team B"]), 5)
        self.assertEqual(by_team["Team A"][0]["opponent"], "V")
        self.assertEqual(by_team["Team B"][0]["opponent"], "W")

    def test_same_ground_history_normalizes_bbl_abbreviations(self):
        rows = [
            {"date": f"2025-02-{i:02d}", "teams": teams, "score": "150/5 vs 140/8"}
            for i, teams in enumerate(
                ["Sixers vs Stars", "Heat vs Thunder", "Sydney Sixers vs Renegades",
                 "Brisbane Heat vs Hurricanes", "Sixers vs Scorchers",
                 "Heat vs Strikers", "Sixers vs Thunder", "Heat vs Stars",
                 "Sixers vs Heat", "Heat vs Renegades"], 1
            )
        ]
        by_team = MODULE.build_same_ground_by_team(rows, ["Sydney Sixers", "Brisbane Heat"])
        self.assertEqual(len(by_team["Sydney Sixers"]), 5)
        self.assertEqual(len(by_team["Brisbane Heat"]), 5)
        self.assertEqual(by_team["Sydney Sixers"][0]["opponent"], "Heat")
        self.assertEqual(by_team["Brisbane Heat"][0]["opponent"], "Renegades")

    def test_junction_oval_uses_canonical_melbourne_slug(self):
        self.assertEqual(
            MODULE.venue_url("Junction Oval, Melbourne, Australia"),
            "https://fenstats.in/venue/junction-oval-melbourne",
        )

    def test_ninja_stadium_resolves_to_bellerive_oval_fenstats_slug(self):
        self.assertEqual(MODULE.canonical_ground("Ninja Stadium (Bellerive Oval), Hobart, Australia"), "bellerive oval")
        self.assertEqual(
            MODULE.venue_url("Ninja Stadium (Bellerive Oval), Hobart, Australia"),
            "https://fenstats.in/venue/bellerive-oval-hobart",
        )


    def test_selects_mens_t20_family_panes_not_larger_odi_or_womens_tables(self):
        def pane(gender, fmt, count=1):
            rows = "".join(
                f'<tr><td data-l="Date">{day} Jan 2026</td></tr>'
                for day in range(1, count + 1)
            )
            panel = (
                f'<section data-sec="matches"><h2>Recent Matches All {count} · {fmt}</h2>'
                f'<button>Show all {count} matches</button><table><tr><th>Date</th></tr>'
                f'{rows}</table></section>'
            )
            return f'<div class="vpane" data-g="{gender}" data-f="{fmt}">{panel}</div>'

        html = (
            pane("mens", "T20s", 2)
            + pane("mens", "T20I", 1)
            + pane("mens", "ODI", 8)
            + pane("womens", "T20s", 7)
        )
        selected = MODULE.select_t20_family_match_panels(html, "male")
        self.assertEqual({fmt for fmt, _ in selected}, {"T20s", "T20I"})
        self.assertEqual(
            {fmt: MODULE.exhaustive_match_index(panel)["observed_total"] for fmt, panel in selected},
            {"T20s": 2, "T20I": 1},
        )

    def test_exhaustive_index_accepts_current_all_t20i_label(self):
        panel = """
        <section data-sec="matches">
          <h2>Recent Matches at Melbourne Cricket Ground All 1 · T20I</h2>
          <table><tr><th>Date</th></tr>
            <tr><td data-l="Date">31 Oct 2025</td></tr>
          </table>
          <p>Every T20I match at Melbourne Cricket Ground since 2008 (1 matches).</p>
        </section>
        """
        self.assertEqual(MODULE.exhaustive_match_index(panel), {
            "declared_total": 1, "observed_total": 1,
        })

    def test_expanded_all_matches_panel_wins_over_last20_preview(self):
        preview = """
        <section data-sec="matches">
          <h2>Last 20 Recent Matches</h2>
          <table><tr><th>Date</th></tr><tr><td>15 Dec 2026</td></tr></table>
        </section>
        """
        expanded = """
        <section data-sec="matches">
          <h2>Recent Matches at The Gabba</h2>
          <button>Show all 97 matches</button>
          <table><tr><th>Date</th></tr>
            <tr><td>15 Dec 2026</td></tr>
            <tr><td>22 Dec 2024</td></tr>
            <tr><td>23 Dec 2022</td></tr>
            <tr><td>29 Jan 2021</td></tr>
            <tr><td>23 Dec 2020</td></tr>
            <tr><td>19 Dec 2018</td></tr>
          </table>
        </section>
        """
        selected = MODULE.select_matches_panel([preview, expanded])
        self.assertEqual(selected, expanded)
        self.assertEqual(len(__import__("re").findall(r"<tr\b", selected, __import__("re").I)), 7)

    def test_expanded_venue_rows_fill_five_same_ground_appearances_for_each_team(self):
        rows = []
        for index, (date, teams) in enumerate([
            ("2025-12-27", "Heat vs Strikers"),
            ("2024-12-22", "Strikers vs Heat"),
            ("2022-12-23", "Heat vs Strikers"),
            ("2021-01-29", "Strikers vs Heat"),
            ("2020-12-23", "Strikers vs Heat"),
            ("2018-12-19", "Heat vs Strikers"),
        ]):
            rows.append({
                "date": date, "teams": teams, "score": "179/9 (20.0) vs 172/9 (19.5)",
                "result": "Heat won by 7 runs", "venue": "The Gabba, Brisbane, Australia",
                "format": "T20", "gender": "male", "gender_evidence": "male",
                "competition": "Big Bash League",
                "source": "https://fenstats.in/venue/brisbane-cricket-ground-woolloongabba-brisbane",
                "source_url": "https://fenstats.in/venue/brisbane-cricket-ground-woolloongabba-brisbane",
                "match_id": "fenstats:" + date + ":" + str(index),
                "validation_status": "verified", "scorecard_verified": True,
            })
        data = {
            "target_match": {"team_1": "Brisbane Heat", "team_2": "Adelaide Strikers"},
            "venue_last_10_matches": [],
            "same_ground_last_5": {"by_team": {}},
        }
        MODULE.apply_filtered_rows(
            data, "The Gabba, Brisbane, Australia", rows,
            {
                "complete": True,
                "source_url": "https://fenstats.in/venue/brisbane-cricket-ground-woolloongabba-brisbane",
                "declared_total": 6,
                "observed_total": 6,
                "format": "T20",
                "gender": "male",
            },
        )
        self.assertEqual(len(data["same_ground_last_5"]["by_team"]["Adelaide Strikers"]), 5)
        self.assertEqual(data["same_ground_last_5"]["coverage_by_team"], {
            "Brisbane Heat": 5, "Adelaide Strikers": 5,
        })
        self.assertTrue(data["same_ground_last_5"]["coverage_complete"])
        self.assertEqual(data["same_ground_last_5"]["coverage_index"]["declared_total"], 6)
        self.assertTrue(data["same_ground_last_5"]["verified"])

    def test_exhaustive_match_count_requires_expanded_all_matches_total(self):
        panel = """
        <section data-sec="matches">
          <h2>Recent Matches at Perth Stadium</h2>
          <button>Show all 57 matches</button>
          <table><tr><th>Date</th></tr>
            <tr><td data-l="Date">20 Dec 2026</td></tr>
          </table>
        </section>
        """
        self.assertIsNone(MODULE.exhaustive_match_index(panel))
        matching = panel.replace("Show all 57 matches", "Show all 1 matches")
        self.assertEqual(MODULE.exhaustive_match_index(matching), {
            "declared_total": 1, "observed_total": 1,
        })
        preview = panel.replace("Show all 57 matches", "Last 20 matches")
        self.assertIsNone(MODULE.exhaustive_match_index(preview))

    def test_incomplete_index_cannot_claim_exhaustive_same_ground_coverage(self):
        rows = [
            {
                "date": f"2025-12-{day:02d}", "teams": "Heat vs Strikers",
                "score": "179/9 (20.0) vs 172/9 (19.5)", "result": "Heat won by 7 runs",
                "venue": "The Gabba, Brisbane, Australia", "format": "T20", "gender": "male",
                "gender_evidence": "male", "source": "https://fenstats.in/venue/gabba",
                "source_url": "https://fenstats.in/venue/gabba",
            }
            for day in range(1, 7)
        ]
        data = {
            "target_match": {"team_1": "Brisbane Heat", "team_2": "Adelaide Strikers"},
            "venue_last_10_matches": [],
            "same_ground_last_5": {
                "coverage_complete": True,
                "coverage_source_url": "https://fenstats.in/venue/gabba",
                "coverage_by_team": {"Brisbane Heat": 5, "Adelaide Strikers": 5},
            },
        }
        MODULE.apply_filtered_rows(
            data, "The Gabba, Brisbane, Australia", rows,
            {
                "complete": True,
                "source_url": "https://fenstats.in/venue/brisbane-cricket-ground-woolloongabba-brisbane",
                "declared_total": 7,
                "observed_total": 6,
                "format": "T20",
                "gender": "male",
            },
        )
        same = data["same_ground_last_5"]
        self.assertNotIn("coverage_complete", same)
        self.assertNotIn("coverage_source_url", same)
        self.assertNotIn("coverage_by_team", same)

    def test_current_recent_matches_panel_is_used_when_last20_label_is_absent(self):
        panel = """
        <section data-sec="matches">
          <h2>Recent Matches at Bellerive Oval, Hobart</h2>
          <table><tr><td data-l="Date">17 Dec 2026</td></tr></table>
        </section>
        """
        self.assertEqual(MODULE.select_matches_panel([panel]), panel)

    def test_gabba_uses_fenstats_brisbane_ground_slug(self):
        self.assertEqual(
            MODULE.venue_url("The Gabba, Brisbane, Australia"),
            "https://fenstats.in/venue/brisbane-cricket-ground-woolloongabba-brisbane",
        )
        self.assertEqual(
            MODULE.venue_url("Brisbane Cricket Ground, Woolloongabba, Brisbane"),
            "https://fenstats.in/venue/brisbane-cricket-ground-woolloongabba-brisbane",
        )

    def test_fenstats_rows_need_explicit_page_gender_evidence(self):
        row = {
            "format": "T20", "venue": "Sydney Cricket Ground",
            "teams": "Sydney Sixers vs Brisbane Heat", "competition": "T20",
            "score": "160/5 (20.0) vs 159/7 (20.0)",
            "gender": "male", "source": "https://fenstats.in/venue/sydney-cricket-ground",
        }
        self.assertFalse(MODULE.is_exact_ground_t20(row, "Sydney Cricket Ground", "male"))
        row["gender_evidence"] = "male"
        self.assertTrue(MODULE.is_exact_ground_t20(row, "Sydney Cricket Ground", "male"))

    def test_venue_sample_excludes_opposite_gender_records(self):
        row = {
            "format": "WT20",
            "venue": "Junction Oval, Melbourne",
            "teams": "Stars Women vs Renegades Women",
            "competition": "Women's Big Bash League",
            "score": "160/5 (20.0) vs 159/7 (20.0)",
        }
        self.assertFalse(MODULE.is_exact_ground_t20(row, "Junction Oval, Melbourne, Australia", "male"))
        self.assertTrue(MODULE.is_exact_ground_t20(row, "Junction Oval, Melbourne, Australia", "female"))

    def test_unlabelled_generic_venue_record_is_not_assumed_mens(self):
        row = {
            "format": "T20",
            "venue": "Sydney Cricket Ground, Sydney",
            "teams": "Sydney Sixers vs Brisbane Heat",
            "competition": "Big Bash League",
            "score": "160/5 (20.0) vs 159/7 (20.0)",
        }
        self.assertFalse(MODULE.is_exact_ground_t20(row, "Sydney Cricket Ground, Sydney", "male"))

    def test_target_gender_inferred_from_fixture_teams(self):
        self.assertEqual(MODULE.target_gender({"team_1":"Stars Women","team_2":"Renegades Women"}), "female")
        self.assertEqual(MODULE.target_gender({"team_1":"Melbourne Stars","team_2":"Hobart Hurricanes"}), "male")

    def test_overs_filter_rejects_innings_beyond_twenty_overs(self):
        self.assertFalse(MODULE.innings_within_t20_limit("200/4 (21.0) vs 100/3 (18.0)"))

    def test_overs_filter_accepts_regulation_t20_scorecard(self):
        self.assertTrue(MODULE.innings_within_t20_limit("160/5 (20.0) vs 159/7 (19.5)"))


if __name__ == "__main__":
    unittest.main()
