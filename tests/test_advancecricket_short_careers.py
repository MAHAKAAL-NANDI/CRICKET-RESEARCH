import unittest
from unittest.mock import patch

from scripts.audit_advancecricket_short_careers import (
    audit_player,
    profile_t20_total,
)
from scripts.validate_research_ready import validate_player_history_coverage


class AdvanceCricketShortCareerTests(unittest.TestCase):
    def test_profile_total_counts_t20_families_and_excludes_hundred(self):
        html = """
        <p>Will Malajczuk is a professional cricketer.</p>
        <p>In BBL, Will Malajczuk has played 3 matches.</p>
        <p>In HUNDRED, Will Malajczuk has played 8 matches.</p>
        <p>In DODI, Will Malajczuk has played 15 matches.</p>
        """
        total, formats = profile_t20_total(html, "Will Malajczuk")
        self.assertEqual(total, 3)
        self.assertEqual(formats, {"BBL": 3})

    def test_profile_total_normalizes_curly_apostrophes(self):
        html = "<p>Aidan O’Connor is a player. In BBL, Aidan O’Connor has played 3 matches.</p>"
        total, formats = profile_t20_total(html, "Aidan O'Connor")
        self.assertEqual(total, 3)
        self.assertEqual(formats, {"BBL": 3})

    def test_audit_requires_independent_total_to_match_all_official_scorecards(self):
        player = {
            "name": "Will Malajczuk",
            "history_required_records": 10,
            "recent_matches": [
                {
                    "date": date, "opponent": opponent, "format": "T20",
                    "gender": "male", "match_id": match_id,
                    "source": url, "sources": [url],
                    "batting": {"runs": runs}, "bowling": {"status": "did_not_bowl"},
                }
                for date, opponent, match_id, url, runs in [
                    ("2026-12-26", "Melbourne Stars", "ca_fixture_40731",
                     "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40731", 10),
                    ("2026-12-20", "Hobart Hurricanes", "ca_fixture_40725",
                     "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40725", 6),
                    ("2026-12-12", "Melbourne Renegades", "ca_fixture_40719",
                     "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40719", 31),
                ]
            ],
        }
        profile_url = "https://advancecricket.com/player/will-malajczuk/23592928"
        def fake_fetch(url):
            if url == profile_url:
                return b"<p>Will Malajczuk</p><p>In BBL, Will Malajczuk has played 3 matches.</p>"
            return b"<html>Will Malajczuk official scorecard</html>"
        with patch("scripts.audit_advancecricket_short_careers.fetch", side_effect=fake_fetch):
            changed, message = audit_player(player, "2026-12-30")
        self.assertTrue(changed, message)
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertEqual(player["history_verified_records"], 3)
        self.assertTrue(validate_player_history_coverage(player)[0])
        self.assertEqual(len(player["history_career_coverage"]["evidence"][0]["source_urls"]), 3)

    def test_audit_does_not_mark_short_career_when_independent_total_disagrees(self):
        player = {
            "name": "Will Malajczuk",
            "recent_matches": [
                {
                    "date": "2026-12-26", "opponent": "Melbourne Stars",
                    "format": "T20", "gender": "male", "match_id": "ca_fixture_40731",
                    "source": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40731",
                    "sources": ["https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40731"],
                    "batting": {"runs": 10}, "bowling": {"status": "did_not_bowl"},
                }
            ],
        }
        profile_url = "https://advancecricket.com/player/will-malajczuk/23592928"
        with patch("scripts.audit_advancecricket_short_careers.fetch",
                   side_effect=lambda url: (
                       b"<p>Will Malajczuk</p><p>In BBL, Will Malajczuk has played 3 matches.</p>"
                       if url == profile_url else b"Will Malajczuk scorecard"
                   )):
            changed, message = audit_player(player, "2026-12-30")
        self.assertFalse(changed)
        self.assertIn("only 1 verified scorecards", message)
        self.assertNotIn("history_career_coverage", player)


if __name__ == "__main__":
    unittest.main()
