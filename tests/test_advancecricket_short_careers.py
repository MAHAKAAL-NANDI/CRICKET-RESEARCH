import unittest
from unittest.mock import patch

from scripts.audit_advancecricket_short_careers import (
    audit_player,
    capture_identity_page_evidence,
    profile_t20_total,
)
from scripts.validate_research_ready import validate_player_history_coverage


def _identity_source_evidence(urls, stable_id, dob, team, country):
    import hashlib
    body = f"<html>{stable_id} {dob} {team} {country}</html>"
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return [
        {"source_url": url, "retrieved_at": "2026-12-29T10:00:00Z",
         "response_body": body, "content_sha256": digest}
        for url in urls
    ]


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
            "history_identity_corroboration": {
                "stable_player_id": "ca-player-will-malajczuk-23592928",
                "date_of_birth": "2006-01-01", "team": "Melbourne Stars", "country": "Australia",
                "source_evidence": _identity_source_evidence(["https://www.cricket.com.au/players/will-malajczuk", "https://cricsheet.org/players/will-malajczuk"], "ca-player-will-malajczuk-23592928", "2006-01-01", "Melbourne Stars", "Australia"),
            },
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

    def test_audit_accepts_ntd_official_scorecards_for_albert_short_career(self):
        player = {
            "name": "Albert Esterhuysen",
            "history_identity_corroboration": {
                "stable_player_id": "ntd-player-albert-esterhuysen-64278686",
                "date_of_birth": "1998-01-01", "team": "Northern Territory", "country": "South Africa",
                "source_evidence": _identity_source_evidence(["https://cricclubs.com/NTD/players/albert-esterhuysen", "https://advancecricket.com/player/albert-esterhuysen/64278686"], "ntd-player-albert-esterhuysen-64278686", "1998-01-01", "Northern Territory", "South Africa"),
            },
            "recent_matches": [
                {
                    "date": date, "opponent": opponent, "format": "T20",
                    "gender": "male", "match_id": match_id,
                    "source": url, "sources": [url],
                    "batting": {"runs": runs}, "bowling": {"wickets": wickets},
                }
                for date, opponent, match_id, url, runs, wickets in [
                    ("2025-08-24", "Pakistan Shaheens", "cricclubs_ntd:1149",
                     "https://cricclubs.com/NTD/viewScorecard.do?matchId=1149&clubId=1001105", 7, 0),
                    ("2025-08-19", "Adelaide Strikers", "cricclubs_ntd:1112",
                     "https://cricclubs.com/NTD/viewScorecard.do?matchId=1112&clubId=1001105", 11, 0),
                    ("2025-08-17", "Bangladesh", "cricclubs_ntd:1104",
                     "https://cricclubs.com/NTD/viewScorecard.do?matchId=1104&clubId=1001105", 0, 2),
                    ("2025-08-15", "Kingsmen", "cricclubs_ntd:1089",
                     "https://cricclubs.com/NTD/viewScorecard.do?matchId=1089&clubId=1001105", 0, 1),
                ]
            ],
        }
        profile_url = "https://advancecricket.com/player/albert-esterhuysen/64278686"
        def fake_fetch(url):
            if url == profile_url:
                return b"<p>Albert Esterhuysen</p><p>In T20L, Albert Esterhuysen has played 4 matches.</p>"
            return b"<html>Albert Esterhuysen Top End T20 scorecard</html>"
        with patch("scripts.audit_advancecricket_short_careers.fetch", side_effect=fake_fetch):
            changed, message = audit_player(player, "2026-12-30")
        self.assertTrue(changed, message)
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertTrue(validate_player_history_coverage(player)[0])

    def test_audit_uses_fixture_snapshot_when_live_profile_and_scorecards_fail(self):
        import hashlib

        name = "Will Malajczuk"
        profile_snippet = """Will Malajczuk profile.\n| Format | Mat | Inns | Runs |\n| T20s | 2 | 2 | 18 |\n| Tournament | Mat | Runs |\n| BBL | 2 | 18 |"""
        profile_url = "https://advancecricket.com/player/will-malajczuk/23592928"
        snapshot = {
            "retrieved_at": "2026-12-29T00:00:00+00:00",
            "career_profiles": {
                name: {
                    "snippet": profile_snippet,
                    "content_sha256": hashlib.sha256(profile_snippet.encode()).hexdigest(),
                    "career_t20_appearances": 2,
                    "format_counts": {"BBL": 2},
                    "source_url": profile_url,
                    "source_host": "advancecricket.com",
                }
            },
            "ca_scorecards": {},
        }
        records = []
        for fixture_id, date in (("40731", "2026-12-26"), ("40725", "2026-12-20")):
            url = f"https://www.cricket.com.au/web/views/scorecard?fixtureId={fixture_id}"
            excerpt = f"Official scorecard: {name} appeared in this BBL match."
            snapshot["ca_scorecards"][fixture_id] = {
                "content_excerpt": excerpt,
                "content_sha256": hashlib.sha256(excerpt.encode()).hexdigest(),
                "source_url": url,
                "players_present": [name],
            }
            records.append({
                "date": date, "opponent": "Opponent", "format": "T20", "gender": "male",
                "match_id": f"ca_fixture_{fixture_id}", "source": url, "sources": [url],
                "batting": {"runs": 10}, "bowling": {"status": "did_not_bowl"},
            })
        player = {
            "name": name,
            "history_identity_corroboration": {
                "stable_player_id": "ca-player-will-malajczuk-23592928",
                "date_of_birth": "2006-01-01", "team": "Melbourne Stars", "country": "Australia",
                "source_evidence": _identity_source_evidence(["https://www.cricket.com.au/players/will-malajczuk", "https://advancecricket.com/player/will-malajczuk/23592928"], "ca-player-will-malajczuk-23592928", "2006-01-01", "Melbourne Stars", "Australia"),
            },
            "recent_matches": records,
        }
        with patch("scripts.audit_advancecricket_short_careers.fetch", side_effect=RuntimeError("offline")):
            changed, message = audit_player(player, "2026-12-30", snapshot=snapshot)
        self.assertTrue(changed, message)
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertEqual(player["history_career_coverage"]["career_t20_appearances"], 2)
        self.assertEqual(player["history_career_coverage"]["evidence"][0]["retrieved_at"], snapshot["retrieved_at"])

    def test_audit_does_not_mark_short_career_when_independent_total_disagrees(self):
        player = {
            "name": "Will Malajczuk",
            "history_identity_corroboration": {
                "stable_player_id": "ca-player-will-malajczuk-23592928",
                "date_of_birth": "2006-01-01", "team": "Melbourne Stars", "country": "Australia",
                "source_evidence": _identity_source_evidence(["https://www.cricket.com.au/players/will-malajczuk", "https://advancecricket.com/player/will-malajczuk/23592928"], "ca-player-will-malajczuk-23592928", "2006-01-01", "Melbourne Stars", "Australia"),
            },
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


    def test_identity_capture_fetches_and_hashes_real_source_bodies(self):
        import hashlib
        from unittest.mock import Mock

        body = "<html>player-77 2000-02-03 Example Club Example Country</html>"
        player = {"name": "Example Player", "history_identity_corroboration": {
            "stable_player_id": "player-77", "date_of_birth": "2000-02-03",
            "team": "Example Club", "country": "Example Country",
            "source_urls": [
                "https://www.cricket.com.au/player/example",
                "https://advancecricket.com/player/example",
            ],
        }}
        fetcher = Mock(return_value=body.encode("utf-8"))
        captured, message = capture_identity_page_evidence(player, fetcher=fetcher)
        self.assertTrue(captured, message)
        evidence = player["history_identity_corroboration"]["source_evidence"]
        self.assertEqual(len(evidence), 2)
        self.assertEqual({item["content_sha256"] for item in evidence},
                         {hashlib.sha256(body.encode("utf-8")).hexdigest()})
        self.assertTrue(all(item["response_body"] == body for item in evidence))
        self.assertTrue(all(item["retrieved_at"] for item in evidence))

    def test_identity_capture_rejects_unapproved_hosts_and_missing_claims(self):
        from unittest.mock import Mock

        player = {"name": "Example Player", "history_identity_corroboration": {
            "stable_player_id": "player-77", "date_of_birth": "2000-02-03",
            "team": "Example Club", "country": "Example Country",
            "source_urls": [
                "https://attacker.example/player",
                "https://another-attacker.example/player",
            ],
        }}
        captured, message = capture_identity_page_evidence(
            player, fetcher=Mock(return_value=(
                b"<html>player-77 2000-02-03 Example Club Example Country</html>"
            )),
        )
        self.assertFalse(captured)
        self.assertIn("both approved", message)
        self.assertNotIn("source_evidence", player["history_identity_corroboration"])

        player["history_identity_corroboration"]["source_urls"] = [
            "https://www.cricket.com.au/player/example",
            "https://advancecricket.com/player/example",
        ]
        captured, message = capture_identity_page_evidence(
            player, fetcher=Mock(return_value=b"<html>Example Player only</html>"),
        )
        self.assertFalse(captured)
        self.assertIn("both approved", message)
        self.assertNotIn("source_evidence", player["history_identity_corroboration"])

    def test_identity_capture_requires_all_claims(self):
        player = {"name": "Example Player", "history_identity_corroboration": {
            "stable_player_id": "player-77", "date_of_birth": "2000-02-03",
            "team": "Example Club", "country": "",
            "source_urls": ["https://www.cricket.com.au/player/example",
                            "https://advancecricket.com/player/example"],
        }}
        captured, message = capture_identity_page_evidence(player, fetcher=lambda _: b"")
        self.assertFalse(captured)
        self.assertIn("claims are missing", message)


if __name__ == "__main__":
    unittest.main()
