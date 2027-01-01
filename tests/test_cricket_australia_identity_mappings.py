import unittest

from scripts.fetch_cricket_australia_histories import (
    KNOWN_CA_PLAYER_IDS,
    KNOWN_CRICBUZZ_PROFILES,
)


class CricketAustraliaIdentityMappingTests(unittest.TestCase):
    def test_current_bbl_squad_ids_match_official_ca_profiles(self):
        self.assertEqual(KNOWN_CA_PLAYER_IDS["michaelarcher"], "21226")
        self.assertEqual(KNOWN_CA_PLAYER_IDS["oliverpeake"], "14838")
        self.assertEqual(KNOWN_CA_PLAYER_IDS["rileykingsell"], "15459")
        self.assertEqual(KNOWN_CA_PLAYER_IDS["jakescott"], "16840")
        self.assertEqual(KNOWN_CA_PLAYER_IDS["coreyrocchiccioli"], "7110")
        self.assertEqual(KNOWN_CA_PLAYER_IDS["brycejackson"], "11621")
        self.assertEqual(KNOWN_CA_PLAYER_IDS["matthennig"], "22260")

    def test_independent_cricbuzz_profiles_are_exact_name_bound_urls(self):
        self.assertEqual(
            KNOWN_CRICBUZZ_PROFILES["michaelarcher"],
            "https://www.cricbuzz.com/profiles/1468542/michael-archer",
        )
        self.assertEqual(
            KNOWN_CRICBUZZ_PROFILES["oliverpeake"],
            "https://www.cricbuzz.com/profiles/55281/oliver-peake",
        )
        self.assertEqual(
            KNOWN_CRICBUZZ_PROFILES["coreyrocchiccioli"],
            "https://www.cricbuzz.com/profiles/18480/corey-rocchiccioli",
        )


if __name__ == "__main__":
    unittest.main()
