import unittest
from unittest.mock import patch

from scripts.audit_advancecricket_short_careers import (
    audit_no_prior_player,
    profile_confirms_no_t20,
    audit_player,
    capture_identity_page_evidence,
    official_source_url,
    profile_t20_total,
)
from scripts.validate_research_ready import validate_player_history_coverage


def _identity_source_evidence(urls, stable_id, dob, team, country, player_name):
    import hashlib, json
    official_body=json.dumps({"players":[{"id":stable_id,"displayName":player_name,"dob":dob}]})
    cricbuzz_body=(
        f"<html><h1>{player_name}</h1><img alt='{country}'>"
        f"<h2>PERSONAL INFORMATION</h2><div>Born January 01, 2000</div>"
        f"<div>Teams {team}</div><h3>ICC RANKINGS</h3></html>"
    )
    # The fixture DOBs are normalized to 1 January in these focused tests.
    if dob!="2000-01-01":
        import datetime
        day=datetime.date.fromisoformat(dob)
        cricbuzz_body=cricbuzz_body.replace("January 01, 2000",day.strftime("%B %d, %Y"))
    official_url="https://apiv2.cricket.com.au/web/players?playerIds="+stable_id
    independent_url="https://www.cricbuzz.com/profiles/123/"+player_name.lower().replace(" ","-")
    return [
        {"source_url":official_url,"source_player_id":stable_id,"source_role":"official",
         "retrieved_at":"2026-12-29T10:00:00Z","response_body":official_body,
         "content_sha256":hashlib.sha256(official_body.encode()).hexdigest()},
        {"source_url":independent_url,"source_player_id":"123","source_role":"independent",
         "retrieved_at":"2026-12-29T10:01:00Z","response_body":cricbuzz_body,
         "content_sha256":hashlib.sha256(cricbuzz_body.encode()).hexdigest()},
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

    def test_profile_total_accepts_singular_bbl_match_count(self):
        html = """
        <h1>Michael Archer</h1>
        <p>In T20L, Michael Archer has played 9 matches.</p>
        <p>In BBL, Michael Archer has played 1 match.</p>
        """
        total, formats = profile_t20_total(html, "Michael Archer")
        self.assertEqual(total, 10)
        self.assertEqual(formats, {"T20L": 9, "BBL": 1})

    def test_profile_total_parses_cricombo_career_table(self):
        html = """
        <h1>Matt Hennig</h1>
        <table><tr><th>Format</th><th>Matches</th></tr>
        <tr><td>T20 since 2024</td><td>9</td></tr></table>
        """
        total, formats = profile_t20_total(html, "Matt Hennig")
        self.assertEqual(total, 9)
        self.assertEqual(formats, {"T20": 9})

    def test_profile_total_parses_statz_t20_matches_on_record(self):
        html = "<h1>Jake Scott</h1><p>Jake Scott has 4 T20 matches on record.</p>"
        total, formats = profile_t20_total(html, "Jake Scott")
        self.assertEqual(total, 4)
        self.assertEqual(formats, {"T20": 4})

    def test_pcb_scorecards_are_accepted_as_official_short_career_evidence(self):
        row = {
            "source": "https://www.pcb.com.pk/pakistan-shaheens-tour-to-australia-202425/match/35669.html",
            "sources": [],
        }
        self.assertEqual(official_source_url(row), row["source"])

    def test_statz_complete_format_index_confirms_zero_t20_only_when_no_t20_row(self):
        no_t20 = """
        <h1>Riley Kingsell</h1>
        <p>Every format on our scorecards</p>
        <table><tr><th>Format</th><th>Matches</th></tr>
        <tr><td>First-class</td><td>1</td></tr>
        <tr><td>List A</td><td>3</td></tr></table>
        """
        has_t20 = no_t20.replace("</table>", "<tr><td>T20</td><td>1</td></tr></table>")
        self.assertTrue(profile_confirms_no_t20(no_t20, "Riley Kingsell"))
        self.assertFalse(profile_confirms_no_t20(has_t20, "Riley Kingsell"))

    def test_zero_appearance_audit_requires_official_scan_and_independent_profile(self):
        player = {
            "name": "Riley Kingsell",
            "recent_matches": [],
            "history_identity_corroboration": {
                "stable_player_id": "15459",
                "date_of_birth": "2005-09-26",
                "team": "Sydney Sixers",
                "country": "Australia",
                "source_evidence": [{}, {}],
            },
            "history_no_appearances_evidence": [{
                "source_url": "https://apiv2.cricket.com.au/web/fixtures",
                "source_role": "official",
                "content_sha256": "a" * 64,
                "career_t20_appearances": 0,
                "match_ids": [],
                "finding": "no senior men's T20 scorecards found",
            }],
        }
        profile = b"""
        <h1>Riley Kingsell</h1>
        <p>Every format on our scorecards</p>
        <table><tr><th>Format</th><th>Matches</th></tr>
        <tr><td>First-class</td><td>1</td></tr>
        <tr><td>List A</td><td>3</td></tr></table>
        """
        with patch("scripts.audit_advancecricket_short_careers.fetch", return_value=profile):
            changed, message = audit_no_prior_player(player)
        self.assertTrue(changed, message)
        self.assertEqual(player["history_status"], "no_prior_appearances_confirmed")
        self.assertEqual(player["history_verified_records"], 0)
        self.assertEqual(len(player["history_no_appearances_evidence"]), 2)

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
                "source_evidence": _identity_source_evidence([], "ca-player-will-malajczuk-23592928", "2006-01-01", "Melbourne Stars", "Australia", "Will Malajczuk"),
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
                "source_evidence": _identity_source_evidence([], "ntd-player-albert-esterhuysen-64278686", "1998-01-01", "Northern Territory", "South Africa", "Albert Esterhuysen"),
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
                "source_evidence": _identity_source_evidence([], "ca-player-will-malajczuk-23592928", "2006-01-01", "Melbourne Stars", "Australia", "Will Malajczuk"),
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
                "source_evidence": _identity_source_evidence([], "ca-player-will-malajczuk-23592928", "2006-01-01", "Melbourne Stars", "Australia", "Will Malajczuk"),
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



    def test_identity_capture_joins_real_ca_and_cricbuzz_profile_bodies(self):
        import hashlib, json
        from unittest.mock import Mock

        ca_body=json.dumps({"players":[{"id":"77","displayName":"Example Player","dob":"2000-01-01"}]})
        cricbuzz_body=(
            "<html><img alt='example-player'><h1>Example Player</h1><img alt='Example Country'><h2>PERSONAL INFORMATION</h2>"
            "<h2>PERSONAL INFORMATION</h2><div>Born January 01, 2000 (26 years)</div>"
            "<div>Teams Example Club, Other Club</div><h3>ICC RANKINGS</h3></html>"
        )
        player={
            "name":"Example Player",
            "cricket_australia_player_id":"77",
            "cricket_australia_identity_profile":{
                "player_id":"77","source_url":"https://apiv2.cricket.com.au/web/players?playerIds=77",
                "response_body":ca_body,"retrieved_at":"2026-12-31T08:00:00Z",
            },
            "cricbuzz_profile_url":"https://www.cricbuzz.com/profiles/123/example-player",
        }
        captured,message=capture_identity_page_evidence(
            player,"Example Club",fetcher=Mock(return_value=cricbuzz_body.encode())
        )
        self.assertTrue(captured,message)
        evidence=player["history_identity_corroboration"]["source_evidence"]
        self.assertEqual(len(evidence),2)
        self.assertEqual(evidence[0]["content_sha256"],hashlib.sha256(ca_body.encode()).hexdigest())
        self.assertEqual(evidence[1]["content_sha256"],hashlib.sha256(cricbuzz_body.encode()).hexdigest())
        self.assertEqual(player["history_identity_corroboration"]["country"],"Example Country")
        from scripts.validate_research_ready import _has_identity_corroboration
        self.assertTrue(_has_identity_corroboration(player))

        # A national-team player's country and current team can be identical.
        same_country_team_body=(
            "<html><h1>Example Player</h1><img alt='Example Country'><h2>PERSONAL INFORMATION</h2>"
            "<div>Born January 01, 2000</div><div>Teams Example Country</div>"
            "<h3>ICC RANKINGS</h3></html>"
        )
        same_player=dict(player)
        same_player["cricbuzz_profile_url"]="https://www.cricbuzz.com/profiles/123/example-player"
        captured,message=capture_identity_page_evidence(
            same_player,"Example Country",fetcher=lambda _:same_country_team_body.encode()
        )
        self.assertTrue(captured,message)
        self.assertEqual(same_player["history_identity_corroboration"]["country"],"Example Country")

    def test_identity_capture_rejects_wrong_name_dob_or_missing_team(self):
        import json
        from unittest.mock import Mock

        ca_body=json.dumps({"players":[{"id":"77","displayName":"Example Player","dob":"2000-01-01"}]})
        base={
            "name":"Example Player","cricket_australia_player_id":"77",
            "cricket_australia_identity_profile":{
                "player_id":"77","source_url":"https://apiv2.cricket.com.au/web/players?playerIds=77",
                "response_body":ca_body,"retrieved_at":"2026-12-31T08:00:00Z",
            },
            "cricbuzz_profile_url":"https://www.cricbuzz.com/profiles/123/example-player",
        }
        wrong_dob="<html><h1>Example Player</h1><img alt='Example Country'><h2>PERSONAL INFORMATION</h2><div>Born January 02, 2000</div><div>Teams Example Club</div><h3>ICC RANKINGS</h3></html>"
        captured,message=capture_identity_page_evidence(dict(base),"Example Club",fetcher=Mock(return_value=wrong_dob))
        self.assertFalse(captured)
        self.assertIn("dates of birth do not match",message)
        missing_team="<html><h1>Example Player</h1><img alt='Example Country'><h2>PERSONAL INFORMATION</h2><div>Born January 01, 2000</div><div>Teams Other Club</div><h3>ICC RANKINGS</h3></html>"
        captured,message=capture_identity_page_evidence(dict(base),"Example Club",fetcher=Mock(return_value=missing_team))
        self.assertFalse(captured)
        self.assertIn("does not list",message)

    def test_identity_capture_supports_current_cricbuzz_profile_layout(self):
        import json
        from unittest.mock import Mock

        ca_body=json.dumps({"players":[{"id":"77","displayName":"Example Player","dob":"2000-01-01"}]})
        cricbuzz_body=(
            "<html><body><div><span class='text-xl font-bold text-[#000000DE]'>Example Player</span>"
            "<span>Example Country</span></div><h3>PERSONAL INFORMATION</h3>"
            "<div>Born</div><div>January 01, 2000 (26 years)</div>"
            "<div>Teams</div><div>Example Club, Other Club</div></body></html>"
        )
        player={
            "name":"Example Player",
            "cricket_australia_player_id":"77",
            "cricket_australia_identity_profile":{
                "player_id":"77",
                "source_url":"https://apiv2.cricket.com.au/web/players?playerIds=77",
                "response_body":ca_body,
                "retrieved_at":"2026-12-31T08:00:00Z",
            },
            "cricbuzz_profile_url":"https://www.cricbuzz.com/profiles/123/example-player",
        }
        captured,message=capture_identity_page_evidence(
            player,"Example Club",fetcher=Mock(return_value=cricbuzz_body.encode())
        )
        self.assertTrue(captured,message)
        self.assertEqual(player["history_identity_corroboration"]["player_name"],"Example Player")
        self.assertEqual(player["history_identity_corroboration"]["team"],"Example Club")
        self.assertEqual(player["history_identity_corroboration"]["country"],"Example Country")


    def test_profile_total_parses_mr_cricket_uae_t20_series_table(self):
        html = """
        <h1>Bryce Jackson</h1>
        <table>
          <tr><th>Tournament</th><th>Format</th><th>Mat</th></tr>
          <tr><td>Top End T20 Series</td><td>t20</td><td>5</td></tr>
        </table>
        """
        total, formats = profile_t20_total(html, "Bryce Jackson")
        self.assertEqual(total, 5)
        self.assertEqual(formats, {"T20": 5})

    def test_cricmetric_full_scorecard_is_an_approved_short_career_source(self):
        row = {
            "source": "https://cricmetric.com/match/tet2025_08",
            "sources": [],
        }
        self.assertEqual(official_source_url(row), row["source"])


if __name__ == "__main__":
    unittest.main()
