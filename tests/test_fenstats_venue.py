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

    def test_explicit_last20_panel_records_exhaustive_same_ground_audit(self):
        source = "https://fenstats.in/venue/ground-x"
        rows = []
        for i in range(1, 11):
            team = "Team A" if i % 2 else "Team B"
            rows.append({
                "date": f"2025-01-{i:02d}", "teams": f"{team} vs Opponent {i}",
                "score": "150/5 (20.0) vs 140/8 (20.0)",
                "result": f"{team} won by 10 runs", "venue": "Ground X",
                "format": "T20", "gender": "male", "gender_evidence": "male",
                "source": source, "source_url": source, "match_id": f"m{i}",
            })
        data = {"target_match": {"team_1": "Team A", "team_2": "Team B"}}
        MODULE.apply_filtered_rows(
            data, "Ground X", rows,
            coverage_source_url=source, coverage_complete=True,
        )
        same = data["same_ground_last_5"]
        self.assertTrue(same["coverage_complete"])
        self.assertTrue(same["verified"])
        self.assertEqual(same["coverage_source_url"], source)
        self.assertEqual(same["coverage_by_team"], {"Team A": 5, "Team B": 5})

    def test_generic_recent_matches_panel_cannot_claim_exhaustive_same_ground_audit(self):
        source = "https://fenstats.in/venue/ground-x"
        rows = []
        for i in range(1, 11):
            team = "Team A" if i % 2 else "Team B"
            rows.append({
                "date": f"2025-01-{i:02d}", "teams": f"{team} vs Opponent {i}",
                "score": "150/5 (20.0) vs 140/8 (20.0)",
                "result": f"{team} won by 10 runs", "venue": "Ground X",
                "format": "T20", "gender": "male", "gender_evidence": "male",
                "source": source, "source_url": source, "match_id": f"m{i}",
            })
        data = {"target_match": {"team_1": "Team A", "team_2": "Team B"}}
        MODULE.apply_filtered_rows(
            data, "Ground X", rows, coverage_source_url=source,
            coverage_complete=False,
        )
        self.assertFalse(data["same_ground_last_5"]["coverage_complete"])
        self.assertFalse(data["same_ground_last_5"]["verified"])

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
