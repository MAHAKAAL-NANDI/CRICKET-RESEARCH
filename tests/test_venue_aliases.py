import unittest

from scripts.fetch_cricsheet_histories import ground_norm
from scripts.fetch_fenstats_venue import is_exact_ground_t20


class VenueAliasTests(unittest.TestCase):
    def test_perth_optus_alias_matches_cricsheet_ground(self):
        self.assertEqual(ground_norm("Perth Stadium (Optus Stadium)"), "perth stadium")
        self.assertEqual(ground_norm("Perth Stadium"), "perth stadium")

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


if __name__ == "__main__":
    unittest.main()
