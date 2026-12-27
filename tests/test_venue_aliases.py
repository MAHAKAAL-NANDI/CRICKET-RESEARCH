import unittest

from scripts.fetch_cricsheet_histories import ground_norm, parse_ground_match
from scripts.fetch_fenstats_venue import is_exact_ground_t20
from scripts.section_research_engines import _same_venue


class VenueAliasTests(unittest.TestCase):
    def test_perth_optus_alias_matches_cricsheet_ground(self):
        self.assertEqual(ground_norm("Perth Stadium (Optus Stadium)"), "perth stadium")
        self.assertEqual(ground_norm("Perth Stadium"), "perth stadium")

    def test_engie_stadium_matches_historical_sydney_showground_name(self):
        self.assertEqual(ground_norm("ENGIE Stadium, Sydney, Australia"), "sydney showground stadium")
        self.assertEqual(ground_norm("Sydney Showground Stadium"), "sydney showground stadium")
        self.assertEqual(ground_norm("Sydney Showground Stadium, Sydney"), "sydney showground stadium")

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
        html = """
          <button class="vseg-btn on" data-vg="mens" aria-pressed="true">Men's</button>
          <button class="vseg-btn" data-vg="womens" aria-pressed="false">Women's</button>
        """
        self.assertEqual(selected_page_gender(html), "male")

    def test_fenstats_uses_active_womens_tab(self):
        from scripts.fetch_fenstats_venue import selected_page_gender
        html = """
          <button class="vseg-btn" data-vg="mens" aria-pressed="false">Men's</button>
          <button class="vseg-btn on" data-vg="womens" aria-pressed="true">Women's</button>
        """
        self.assertEqual(selected_page_gender(html), "female")

    def test_fenstats_rejects_page_without_active_gender_tab(self):
        from scripts.fetch_fenstats_venue import selected_page_gender
        self.assertEqual(selected_page_gender("<button>Men's Women's</button>"), "unknown")

    def test_eden_park_outer_oval_is_the_same_ground_as_kennards(self):
        current = "Kennards Hire Community Oval, Auckland, New Zealand"
        for old in ("Eden Park Outer Oval", "Eden Park Outer Oval, Auckland"):
            self.assertEqual(ground_norm(old), ground_norm(current))
            self.assertTrue(_same_venue(old, current))

    def test_main_eden_park_never_matches_the_outer_oval(self):
        names = ("Kennards Hire Community Oval, Auckland", "Eden Park Outer Oval, Auckland")
        for outer in names:
            for main in ("Eden Park", "Eden Park, Auckland"):
                self.assertFalse(_same_venue(main, outer))
                self.assertIsNotNone(self._parse(outer, outer))
                self.assertIsNone(self._parse(main, outer), (main, outer))
                self.assertIsNone(self._parse(outer, main), (outer, main))

    def test_cricsheet_accepts_old_name_for_current_target(self):
        self.assertIsNotNone(self._parse(
            "Eden Park Outer Oval, Auckland", "Kennards Hire Community Oval"
        ))

    @staticmethod
    def _parse(match_venue, target_venue):
        delivery = {"runs": {"total": 1}}
        payload = {
            "info": {
                "dates": ["2025-01-01"], "venue": match_venue, "gender": "male",
                "match_type": "T20", "teams": ["A", "B"], "outcome": {"winner": "A"},
            },
            "innings": [{"team": team, "overs": [{"deliveries": [delivery]}]} for team in ("A", "B")],
        }
        return parse_ground_match(payload, "1.json", "test", "2026-12-27", target_venue)


if __name__ == "__main__":
    unittest.main()
