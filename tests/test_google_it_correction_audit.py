import unittest

from scripts.validate_squad_preview import validate_correction_audit


class GoogleITCorrectionAuditTests(unittest.TestCase):
    def test_detects_duplicate_match_ids_within_a_panel(self):
        row = {"match_id": "m-1", "date": "2026-01-01", "score": "100 vs 90"}
        data = {"h2h_last_5": [row, dict(row)]}
        with self.assertRaisesRegex(SystemExit, "duplicate match record"):
            validate_correction_audit(data, ["A", "B"], "2026-12-30")

    def test_detects_conflicting_scorecard_across_sections(self):
        data = {
            "h2h_last_5": [{
                "match_id": "m-1", "date": "2026-01-01",
                "score": "100/4 vs 90/8", "teams": "A vs B", "venue": "Ground One",
            }],
            "venue_last_10_matches": [{
                "match_id": "m-1", "date": "2026-01-01",
                "score": "110/4 vs 90/8", "venue": "Ground One",
            }],
        }
        with self.assertRaisesRegex(SystemExit, "conflicting score_pair"):
            validate_correction_audit(data, ["A", "B"], "2026-12-30")

    def test_accepts_same_match_with_different_panel_score_shapes(self):
        data = {
            "h2h_last_5": [{
                "match_id": "m-1", "date": "2026-01-01",
                "score": "100/4 vs 90/8", "teams": "A vs B", "venue": "Ground One",
            }],
            "team_last_5": {
                "A": [{
                    "match_id": "m-1", "date": "2026-01-01",
                    "score": "100/4", "opponent_score": "90/8", "team": "A",
                }]
            },
        }
        result = validate_correction_audit(data, ["A", "B"], "2026-12-30")
        self.assertEqual(result["match_ids_cross_checked"], 1)

    def test_exact_ground_panel_allows_other_teams(self):
        data = {"venue_last_10_matches": [{
            "match_id": "ground-match-1", "date": "2026-01-01",
            "score": "170/5 vs 165/8", "team": "Sydney Sixers",
            "format": "T20", "gender": "male",
        }]}
        result = validate_correction_audit(data, ["Brisbane Heat", "Adelaide Strikers"], "2026-12-30")
        self.assertEqual(result["match_ids_cross_checked"], 1)

    def test_rejects_wrong_gender_or_format(self):
        data = {"venue_last_10_matches": [{
            "date": "2026-01-01", "score": "100 vs 90",
            "format": "ODI", "gender": "male",
        }]}
        with self.assertRaisesRegex(SystemExit, "non-men's-T20"):
            validate_correction_audit(data, ["A", "B"], "2026-12-30")

    def test_rejects_post_fixture_record(self):
        data = {"h2h_last_5": [{
            "date": "2026-12-30", "score": "100 vs 90", "teams": "A vs B",
        }]}
        with self.assertRaisesRegex(SystemExit, "post-fixture"):
            validate_correction_audit(data, ["A", "B"], "2026-12-30")


if __name__ == "__main__":
    unittest.main()
