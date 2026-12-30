import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


def load_validator(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FULL = load_validator("validate_research_ready_under_test", "validate_research_ready.py")
PREVIEW = load_validator("validate_squad_preview_under_test", "validate_squad_preview.py")


class WomensT20IHistoryFormatTests(unittest.TestCase):
    def setUp(self):
        self.accepted = {"T20", "T20I", "IT20", "WT20", "WT20I", "W-T20", "W-T20I"}
        self.womens_aliases = {"WT20", "WT20I", "W-T20", "W-T20I"}

    def test_both_validators_accept_gender_tagged_generic_womens_t20i(self):
        for validator in (FULL, PREVIEW):
            with self.subTest(validator=validator.__name__):
                self.assertIsNone(validator.player_history_format_error(
                    "T20I", "female", "female", self.accepted, self.womens_aliases
                ))

    def test_both_validators_reject_untagged_generic_womens_t20i(self):
        for validator in (FULL, PREVIEW):
            with self.subTest(validator=validator.__name__):
                error = validator.player_history_format_error(
                    "T20I", "", "female", self.accepted, self.womens_aliases
                )
                self.assertIn("gender tag", error)

    def test_both_validators_accept_explicit_womens_t20i_alias_without_tag(self):
        for validator in (FULL, PREVIEW):
            with self.subTest(validator=validator.__name__):
                self.assertIsNone(validator.player_history_format_error(
                    "WT20I", "", "female", self.accepted, self.womens_aliases
                ))

    def test_both_validators_reject_wrong_gender_tag(self):
        for validator in (FULL, PREVIEW):
            with self.subTest(validator=validator.__name__):
                self.assertEqual("wrong gender", validator.player_history_format_error(
                    "T20I", "male", "female", self.accepted, self.womens_aliases
                ))

    def test_ground_metrics_recognize_womens_abbreviated_winners(self):
        records = []
        for index in range(10):
            if index % 2 == 0:
                teams, score, result = "SA Women vs IND Women", "179/6 vs 150/9", "SA Women won by 29 runs"
            else:
                teams, score, result = "PAK Women vs SA Women", "150/8 vs 151/5", "SA Women won by 5 wickets"
            records.append({"teams": teams, "score": score, "result": result})
        metrics, error = FULL.derive_ground_stats(records)
        self.assertIsNone(error)
        self.assertIsNotNone(metrics)
        self.assertEqual(metrics["highest_successful_chase"], 151)
        self.assertEqual(metrics["lowest_successful_defence"], 179)

    def test_full_validator_normalizes_common_womens_scorecard_abbreviations(self):
        self.assertEqual(FULL.norm_team("SA Women"), "south africa")
        self.assertEqual(FULL.norm_team("SL Women"), "sri lanka")
        self.assertEqual(FULL.norm_team("NWW North West W"), "north west")

    def test_full_validator_matches_h2h_labels_without_women_suffix(self):
        target_sides = {FULL.norm_team("South Africa Women"), FULL.norm_team("India Women")}
        self.assertTrue(FULL.h2h_matchup_matches("India vs South Africa", target_sides))
        self.assertTrue(FULL.h2h_matchup_matches("India Women vs South Africa Women", target_sides))
        self.assertFalse(FULL.h2h_matchup_matches("India vs Australia", target_sides))

    def test_both_validators_normalize_womens_team_name_suffixes(self):
        self.assertEqual(FULL.norm_team("South Africa Women"), "south africa")
        self.assertEqual(FULL.norm_team("South Africa"), "south africa")
        self.assertEqual(PREVIEW.norm("India Women"), "india")
        self.assertEqual(PREVIEW.norm("India"), "india")

    def test_both_venue_validators_require_fixture_gender(self):
        female_row = {"gender": "female"}
        male_row = {"gender": "male"}
        for validator in (FULL, PREVIEW):
            with self.subTest(validator=validator.__name__):
                self.assertTrue(validator.venue_gender_matches(female_row, "female"))
                self.assertFalse(validator.venue_gender_matches(male_row, "female"))
                self.assertTrue(validator.venue_gender_matches(male_row, "male"))
                self.assertFalse(validator.venue_gender_matches(female_row, "male"))

    def test_both_validators_reject_odi_and_test_history(self):
        for validator in (FULL, PREVIEW):
            for match_format in ("ODI", "TEST"):
                with self.subTest(validator=validator.__name__, match_format=match_format):
                    self.assertEqual("unsupported format", validator.player_history_format_error(
                        match_format, "female", "female", self.accepted, self.womens_aliases
                    ))


if __name__ == "__main__":
    unittest.main()
