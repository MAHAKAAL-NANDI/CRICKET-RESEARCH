"""Keep project documentation aligned with the approved GOOGLE IT/Setup 2 policy."""
import unittest
from pathlib import Path

README = Path(__file__).resolve().parents[1] / "README.md"


class DocumentedDeliveryPolicyTests(unittest.TestCase):
    def test_first_telegram_alert_does_not_wait_for_official_xi(self):
        text = README.read_text(encoding="utf-8")
        self.assertIn("Official XI confirmation is not required for the first alert", text)
        self.assertNotIn("Both official playing XIs are confirmed and contain exactly 11 unique players each.", text)

    def test_published_squad_histories_are_retained_until_xi_confirmation(self):
        text = README.read_text(encoding="utf-8")
        self.assertIn("every player in both verified published squads", text)
        self.assertIn("exactly the confirmed 11", text)
        self.assertIn("every player in its verified published squad", text)
        self.assertNotIn("Each team table must contain exactly 11 player entries", text)

    def test_dismissals_do_not_remove_official_xi_or_history_rows(self):
        text = README.read_text(encoding="utf-8")
        self.assertIn("does not remove anyone from the official XI or player-history tables", text)
        self.assertNotIn("A dismissed player is removed from the visible list (both Batting and Bowling rows)", text)
        self.assertNotIn("The report generator then removes both rows for those players", text)
        self.assertIn("player-history tables retain every official-XI member", text)


if __name__ == "__main__":
    unittest.main()
