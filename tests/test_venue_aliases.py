import unittest

from scripts.fetch_cricsheet_histories import ground_norm
from scripts.fetch_fenstats_venue import is_exact_ground_t20


class VenueAliasTests(unittest.TestCase):

    def test_historical_eden_park_outer_oval_alias_maps_to_kennards_hire_community_oval(self):
        self.assertEqual(ground_norm("Eden Park Outer Oval"), "kennards hire community oval")
        self.assertEqual(ground_norm("Kennards Hire Community Oval"), "kennards hire community oval")

    def test_eden_park_main_ground_does_not_match_outer_oval(self):
        self.assertNotEqual(ground_norm("Eden Park"), ground_norm("Eden Park Outer Oval"))

    def test_perth_optus_alias_matches_cricsheet_ground(self):
        self.assertEqual(ground_norm("Perth Stadium (Optus Stadium)"), "perth stadium")
        self.assertEqual(ground_norm("Perth Stadium"), "perth stadium")

    def test_engie_stadium_matches_historical_sydney_showground_name(self):
        self.assertEqual(ground_norm("ENGIE Stadium, Sydney, Australia"), "sydney showground stadium")
        self.assertEqual(ground_norm("Sydney Showground Stadium"), "sydney showground stadium")
        self.assertEqual(ground_norm("Sydney Showground Stadium, Sydney"), "sydney showground stadium")

    def test_nwc_oval_senwes_park_and_jb_marks_are_the_same_ground(self):
        expected = "jb marks oval"
        self.assertEqual(ground_norm("NWC Oval (Senwes Park / JB Marks Oval), Potchefstroom, South Africa"), expected)
        self.assertEqual(ground_norm("Senwes Park, Potchefstroom"), expected)
        self.assertEqual(ground_norm("JB Marks Cricket Oval"), expected)
        self.assertEqual(ground_norm("JB Marks Oval"), expected)

    def test_gabba_matches_brisbane_cricket_ground_archive_alias(self):
        self.assertEqual(ground_norm("The Gabba, Brisbane, Australia"), "brisbane cricket ground")
        self.assertEqual(ground_norm("Gabba"), "brisbane cricket ground")
        self.assertEqual(ground_norm("Brisbane Cricket Ground"), "brisbane cricket ground")

    def test_mcg_aliases_match_melbourne_cricket_ground(self):
        from scripts.venue_names import canonical_ground
        self.assertEqual(canonical_ground("MCG"), "melbourne cricket ground")
        self.assertEqual(canonical_ground("The MCG, Melbourne"), "melbourne cricket ground")
        self.assertEqual(canonical_ground("Melbourne Cricket Ground, Melbourne"), "melbourne cricket ground")
        from scripts.fetch_google_discovered_venue import venue_slug
        self.assertEqual(venue_slug("Melbourne Cricket Ground, Melbourne"), "melbourne-cricket-ground")

    def test_fenstats_accepts_historical_sydney_showground_alias(self):
        row = {
            "format": "T20", "venue": "Sydney Showground Stadium",
            "gender": "male", "gender_evidence": "male",
            "source_url": "https://fenstats.in/venue/sydney-showground-stadium",
        }
        self.assertTrue(is_exact_ground_t20(row, "ENGIE Stadium, Sydney, Australia", "male"))

    def test_google_venue_filter_canonicalizes_optus_alias(self):
        from scripts.fetch_google_discovered_venue import is_eligible_mens_t20_venue_row
        row = {
            "date": "2026-12-20", "format": "T20", "gender": "male",
            "teams": "Hobart Hurricanes vs Perth Scorchers",
            "score": "130/10 (18.4) vs 131/4 (14.0)",
            "result": "Perth Scorchers won by 6 wickets",
            "venue": "Perth Stadium", "source_url": "https://fenstats.in/venue/perth-stadium",
            "gender_evidence": "male",
        }
        self.assertTrue(is_eligible_mens_t20_venue_row(
            row, "Perth Stadium (Optus Stadium), Perth, Australia", "2026-12-26"
        ))

    def test_fenstats_accepts_canonical_perth_name_for_aliased_target(self):
        row = {
            "format": "T20",
            "venue": "Perth Stadium",
            "gender": "male",
            "gender_evidence": "male",
            "source_url": "https://fenstats.in/venue/perth-stadium",
        }
        self.assertTrue(is_exact_ground_t20(
            row, "Perth Stadium (Optus Stadium), Perth, Australia", "male"
        ))

    def test_fenstats_does_not_accept_unknown_gender(self):
        row = {
            "format": "T20",
            "venue": "Perth Stadium",
            "gender": "unknown",
            "gender_evidence": "unknown",
            "source_url": "https://fenstats.in/venue/perth-stadium",
        }
        self.assertFalse(is_exact_ground_t20(
            row, "Perth Stadium (Optus Stadium), Perth, Australia", "male"
        ))

    def test_fenstats_uses_active_mens_tab_not_both_visible_labels(self):
        from scripts.fetch_fenstats_venue import selected_page_gender
        html = '''
          <button class="vseg-btn on" data-vg="mens" aria-pressed="true">Men's</button>
          <button class="vseg-btn" data-vg="womens" aria-pressed="false">Women's</button>
        '''
        self.assertEqual(selected_page_gender(html), "male")

    def test_fenstats_uses_active_womens_tab(self):
        from scripts.fetch_fenstats_venue import selected_page_gender
        html = '''
          <button class="vseg-btn" data-vg="mens" aria-pressed="false">Men's</button>
          <button class="vseg-btn on" data-vg="womens" aria-pressed="true">Women's</button>
        '''
        self.assertEqual(selected_page_gender(html), "female")

    def test_fenstats_rejects_page_without_active_gender_tab(self):
        from scripts.fetch_fenstats_venue import selected_page_gender
        self.assertEqual(selected_page_gender("<button>Men's Women's</button>"), "unknown")



    def test_fenstats_empty_failure_preserves_independent_same_ground_audit(self):
        from scripts.fetch_fenstats_venue import apply_filtered_rows
        audit = {
            "verified": True,
            "coverage_complete": True,
            "coverage_source_url": "https://cricsheet.org/downloads/bbl_male_json.zip",
            "coverage_by_team": {"Sydney Sixers": 5, "Melbourne Renegades": 5},
            "coverage_index": {"complete": True},
            "by_team": {"Sydney Sixers": [{"date": "2026-01-01"}],
                        "Melbourne Renegades": [{"date": "2026-01-02"}]},
        }
        data = {
            "target_match": {
                "team_1": "Sydney Sixers", "team_2": "Melbourne Renegades",
                "venue": "Melbourne Cricket Ground", "gender": "male",
            },
            "venue_last_10_matches": [],
            "same_ground_last_5": audit,
        }
        apply_filtered_rows(data, "Melbourne Cricket Ground", [], None)
        self.assertIs(data["same_ground_last_5"], audit)
        self.assertTrue(data["same_ground_last_5"]["verified"])
        self.assertTrue(data["same_ground_last_5"]["coverage_complete"])


if __name__ == "__main__":
    unittest.main()
