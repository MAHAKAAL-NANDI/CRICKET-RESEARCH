import unittest

from scripts.validate_google_it_fixture import validate_target


class GoogleITFixtureValidationTests(unittest.TestCase):
    def valid_target(self):
        return {
            "team_1": "Brisbane Heat",
            "team_2": "Adelaide Strikers",
            "date": "2026-12-28",
            "time": "1:45 PM IST",
            "venue": "The Gabba, Brisbane, Australia",
            "format": "T20",
            "competition": "Big Bash League",
        }

    def test_accepts_valid_mens_t20_fixture(self):
        self.assertEqual(validate_target(self.valid_target()), [])

    def test_rejects_womens_t20_fixture_before_collectors_run(self):
        target = self.valid_target()
        target["team_1"] = "West Indies Women"
        target["team_2"] = "Pakistan Women"
        self.assertTrue(any("men's cricket" in error for error in validate_target(target)))

    def test_rejects_odi_even_when_other_fixture_fields_are_valid(self):
        target = self.valid_target()
        target["format"] = "ODI"
        self.assertTrue(any("only T20" in error for error in validate_target(target)))

    def test_rejects_unknown_gender_and_missing_timezone(self):
        target = self.valid_target()
        target["gender"] = "unknown"
        target["time"] = "13:45"
        errors = validate_target(target)
        self.assertTrue(any("gender" in error for error in errors))
        self.assertTrue(any("explicit IST/UTC/GMT" in error for error in errors))

    def test_accepts_t20i_with_explicit_mens_gender(self):
        target = self.valid_target()
        target["format"] = "T20I"
        target["gender"] = "men"
        self.assertEqual(validate_target(target), [])


if __name__ == "__main__":
    unittest.main()
