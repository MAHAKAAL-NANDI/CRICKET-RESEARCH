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

    def test_senwes_park_resolves_all_current_venue_aliases(self):
        target = "NWC Oval (Senwes Park / JB Marks Oval), Potchefstroom"
        self.assertEqual(MODULE.canonical_ground(target), "senwes park")
        self.assertEqual(MODULE.venue_url(target), "https://fenstats.in/venue/senwes-park-potchefstroom")

    def test_womens_t20_and_t20i_panels_are_selected_and_reconciled(self):
        def panel(label, count):
            rows = "".join(
                f'<tr><td data-l="Date">{day:02d} Jan 2026</td><td data-l="Match">SA Women vs India Women</td>'
                f'<td data-l="1st innings">150/5 (20.0)</td><td data-l="2nd innings">140/8 (20.0)</td>'
                f'<td data-l="Result">SA Women won by 10 runs</td></tr>'
                for day in range(1, count + 1)
            )
            fmt = "T20I" if "T20I" in label else "T20s"
            return (f'<section data-sec="matches"><h2>Recent Matches at Senwes Park</h2>'
                    f'<p>All {count} · Women\'s {fmt}</p>'
                    f'<p>Every Women\'s {fmt} match at Senwes Park ({count} matches)</p>'
                    f'<table><tr><th>Date</th></tr>{rows}</table></section>')
        panels = [panel("Women's T20s", 16), panel("Women's T20I", 12),
                  panel("Men's T20s", 95)]
        selected = MODULE.select_matches_panels(panels, "female")
        self.assertEqual([row[0] for row in selected], ["T20", "T20I"])
        self.assertEqual([row[2]["declared_total"] for row in selected], [16, 12])
        self.assertEqual([row[2]["observed_total"] for row in selected], [16, 12])

    def test_fenstats_uses_womens_team_aliases_for_same_ground_coverage(self):
        rows = [
            {"date": "2026-12-29", "teams": "SA Women vs IND Women", "score": "179/6 vs 150/9"},
            {"date": "2018-02-13", "teams": "SA Women vs India Women", "score": "164/4 vs 168/3"},
        ]
        by_team = MODULE.build_same_ground_by_team(rows, ["South Africa Women", "India Women"])
        self.assertEqual(len(by_team["South Africa Women"]), 2)
        self.assertEqual(len(by_team["India Women"]), 2)

    def test_apply_filtered_rows_keeps_only_pre_target_womens_scorecards(self):
        venue = "NWC Oval (Senwes Park / JB Marks Oval), Potchefstroom"
        data = {"target_match": {"date": "2026-12-30", "team_1": "South Africa Women", "team_2": "India Women"}}
        rows = []
        for day in range(9, 20):
            rows.append({
                "date": f"2026-12-{day:02d}", "teams": "SA Women vs India Women",
                "score": "179/6 (20.0) vs 150/9 (20.0)", "result": "SA Women won by 29 runs",
                "venue": venue, "format": "T20I", "gender": "female", "gender_evidence": "female",
                "source": "https://fenstats.in/venue/senwes-park-potchefstroom",
                "source_url": "https://fenstats.in/venue/senwes-park-potchefstroom",
                "match_id": f"fenstats:{day}", "validation_status": "verified", "scorecard_verified": True,
            })
        rows.append({**rows[-1], "date": "2026-12-31", "match_id": "future"})
        audit = {
            "complete": True, "source_url": MODULE.venue_url(venue),
            "declared_total": 12, "observed_total": 12, "format": "T20", "gender": "female",
        }
        ordered = MODULE.apply_filtered_rows(data, venue, rows, audit)
        self.assertEqual(len(ordered), 10)
        self.assertTrue(all(row["date"] < "2026-12-30" for row in ordered))
        self.assertEqual(data["same_ground_last_5"]["coverage_by_team"]["India Women"], 5)

    def test_official_bcci_same_ground_scorecard_is_added_before_target_date(self):
        venue = "NWC Oval (Senwes Park / JB Marks Oval), Potchefstroom"
        rows = MODULE.known_official_ground_records(venue, "2026-12-30", "female")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2026-12-29")
        self.assertEqual(rows[0]["score"], "179/6 vs 150/9")
        self.assertEqual(rows[0]["gender"], "female")
        self.assertIn("bcci.tv", rows[0]["source_url"])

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
