import unittest

from scripts.google_it.contracts import (
    EXCLUDED_RESULT_TERMS,
    QUALIFYING_FORMATS,
    SECTION_SPECS,
    VENUE_METRIC_KEYS,
    SectionStatus,
    is_section_complete,
    section_keys,
)


class GoogleItContractTests(unittest.TestCase):
    def test_all_report_sections_have_independent_collectors(self):
        self.assertEqual(len(section_keys()), 8)
        self.assertTrue(all(section.independent_collector for section in SECTION_SPECS))

    def test_required_sections_cover_ground_metrics_and_player_histories(self):
        self.assertEqual(
            set(VENUE_METRIC_KEYS),
            {
                "average_first_innings",
                "average_second_innings",
                "highest_completed_innings",
                "lowest_completed_innings",
                "highest_successful_chase",
                "lowest_successful_defence",
            },
        )
        self.assertIn("player_histories", section_keys())
        self.assertIn("published_squads", section_keys())

    def test_qualifying_formats_are_t20_family_only(self):
        self.assertEqual(QUALIFYING_FORMATS, {"T20", "T20I", "IT20"})
        self.assertIn("DLS", EXCLUDED_RESULT_TERMS)
        self.assertIn("abandoned", EXCLUDED_RESULT_TERMS)

    def test_section_completion_fails_closed(self):
        self.assertTrue(is_section_complete(
            "h2h_last_5", verified_record_count=5,
            required_field_count=20, populated_required_field_count=20,
            validation_errors=0,
        ))
        self.assertFalse(is_section_complete(
            "h2h_last_5", verified_record_count=5,
            required_field_count=20, populated_required_field_count=19,
            validation_errors=0,
        ))
        self.assertFalse(is_section_complete(
            "h2h_last_5", verified_record_count=5,
            required_field_count=20, populated_required_field_count=20,
            validation_errors=1,
        ))
        self.assertFalse(is_section_complete(
            "venue_last_10", verified_record_count=9,
            required_field_count=60, populated_required_field_count=60,
            validation_errors=0,
        ))

    def test_unknown_section_is_rejected(self):
        with self.assertRaises(KeyError):
            is_section_complete(
                "unknown", verified_record_count=1,
                required_field_count=1, populated_required_field_count=1,
                validation_errors=0,
            )

    def test_status_values_are_explicit_and_not_boolean(self):
        self.assertEqual(SectionStatus.COMPLETE_VERIFIED, "complete_verified")
        self.assertEqual(SectionStatus.BLOCKED_SOURCE_ACCESS, "blocked_source_access")
        self.assertEqual(SectionStatus.NOT_FOUND_AFTER_EXHAUSTIVE_SEARCH,
                         "not_found_after_exhaustive_search")


if __name__ == "__main__":
    unittest.main()
