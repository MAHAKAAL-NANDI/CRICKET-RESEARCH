"""Tom Rogers' common and expanded provider names must resolve consistently."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_cricbuzz_player_histories as histories
import poll_cricbuzz_playing_xi as playing_xi
from player_name_aliases import canonical_player_name

FULL = "Thomas Stewart Rogers"


class TomRogersAliasTests(unittest.TestCase):
    def test_matt_gilkes_matches_matthew_gilkes_provider_identity(self):
        self.assertEqual(canonical_player_name("Matt Gilkes"), canonical_player_name("Matthew Gilkes"))

    def test_history_lookup(self):
        self.assertEqual(histories.profile_norm(FULL), histories.profile_norm("Tom Rogers"))

    def test_icc_player_names_match_published_squad_spellings(self):
        self.assertEqual(canonical_player_name("Shahbaz Ahamad"), canonical_player_name("Shahbaz Ahmed"))
        self.assertEqual(canonical_player_name("Tharindu Ratnayake"), canonical_player_name("Tharindu Rathnayake"))
        self.assertEqual(canonical_player_name("Lachy Shaw"), canonical_player_name("Lachlan Shaw"))
        self.assertEqual(canonical_player_name("Oli Patterson"), canonical_player_name("Oliver Patterson"))
        self.assertEqual(canonical_player_name("Mitch Perry"), canonical_player_name("Mitchell Perry"))
        self.assertEqual(histories.profile_norm("Mitch Perry"), histories.profile_norm("Mitchell Perry"))

    def test_womens_cricbuzz_profile_name_variants_resolve_to_published_squad_names(self):
        pairs = [
            ("Chloé Tryon", "Chloe Tryon"),
            ("Sree Charani", "Shree Charani"),
            ("Nandni Sharma", "Nandani Sharma"),
            ("G. Kamalini", "Gunalan Kamalini"),
        ]
        for published, profile in pairs:
            with self.subTest(published=published, profile=profile):
                self.assertEqual(histories.profile_norm(published), histories.profile_norm(profile))

    def test_playing_xi_keeps_squad_display_name(self):
        first = ["Tom Rogers"] + [f"A{i}" for i in range(10)]
        second = [f"B{i}" for i in range(11)]
        data = {"teams": [{"name": "A", "players": [{"name": n} for n in first]},
                          {"name": "B", "players": [{"name": n} for n in second]}]}

        class Page:
            names = [FULL] + first[1:] + second
            def feed(self, page):
                pass

        with patch.object(playing_xi, "PlayingXIHTMLParser", Page):
            selected, why = playing_xi.scorecard_xis("", data, ["A", "B"])
        self.assertEqual(why, "")
        self.assertIn("Tom Rogers", selected["A"])
        self.assertNotIn(FULL, selected["A"])


if __name__ == "__main__":
    unittest.main()
