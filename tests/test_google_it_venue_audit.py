import unittest

from scripts.google_it_bridge import _merge_google_same_ground


class GoogleITVenueAuditTests(unittest.TestCase):
    def test_generic_archive_url_can_back_independent_ground_audit(self):
        teams = ["Sydney Sixers", "Melbourne Renegades"]
        rows = []
        for index in range(5):
            rows.append({
                "date": f"2026-01-{10-index:02d}",
                "team": teams[0], "opponent": teams[1],
                "teams": "Sydney Sixers vs Melbourne Renegades",
                "score": f"{130+index}/8 vs {131+index}/4",
                "result": "Melbourne Renegades won by 6 wickets",
                "venue": "Melbourne Cricket Ground", "format": "T20",
                "source": "https://cricsheet.org/downloads/bbl_male_json.zip",
                "match_id": f"bbl-{index}",
            })
        research = {
            "same_ground_last_5": {
                "coverage_complete": True,
                "coverage_source_url": "https://cricsheet.org/downloads/bbl_male_json.zip",
                "coverage_by_team": {team: 5 for team in teams},
                "by_team": {
                    team: [dict(row, team=team, opponent=teams[1] if team == teams[0] else teams[0])
                           for row in rows]
                    for team in teams
                },
            }
        }
        result = _merge_google_same_ground(
            research, [], {"team_1": teams[0], "team_2": teams[1]},
            {"venue_id": "mcg", "venue_slug": "melbourne-cricket-ground"},
        )
        self.assertTrue(result["verified"])
        self.assertEqual(result["coverage_by_team"], {team: 5 for team in teams})
        self.assertTrue(research["same_ground_last_5"]["verified"])


if __name__ == "__main__":
    unittest.main()

# Regression: generic archive URLs are valid when the underlying venue index is audited.
