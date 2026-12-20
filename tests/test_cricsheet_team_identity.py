import unittest

from scripts.fetch_cricsheet_histories import norm_team

class CricsheetTeamIdentityTests(unittest.TestCase):
    def test_team_suffixes_do_not_break_exact_h2h_identity(self):
        self.assertEqual(norm_team("Melbourne Stars Men"), norm_team("Melbourne Stars"))
        self.assertEqual(norm_team("Brisbane Heat Men"), norm_team("Brisbane Heat"))
        self.assertNotEqual(norm_team("Melbourne Stars Men"), norm_team("Melbourne Renegades Women"))

if __name__ == "__main__":
    unittest.main()
