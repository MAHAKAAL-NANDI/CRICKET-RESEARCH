import unittest
from scripts.history_verification import build_verification, verify_record
from unittest.mock import patch

from scripts.audit_advancecricket_short_careers import (
    audit_player,
    profile_t20_total,
)
from scripts.validate_research_ready import validate_player_history_coverage

def attach_scorecard_evidence(row, player_name, provider, raw):
    row["source_url"] = row["source"]
    row["source_name"] = (
        "Northern Territory Cricket official scorecard" if provider == "cricclubs"
        else "Pakistan Cricket Board official scorecard" if provider == "pcb"
        else "Cricket Australia official scorecard"
    )
    row["match_date"] = row["date"]
    row["player_name"] = player_name
    row["fetched_at"] = "2026-12-29T00:00:00+00:00"
    row["verification"] = build_verification(provider, row["source"], raw,
                                              row["fetched_at"], row, player_name)
    return row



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

    def test_cricketarchive_profile_total_parses_joel_curtis_t20_career(self):
        html = """
        <h1>Joel Curtis</h1>
        <h2>Twenty20 Career Batting and Fielding (2025/26-2026/27)</h2>
        <table><tr><td>Perth Scorchers</td><td>7</td><td>5</td><td>0</td><td>35</td></tr></table>
        <h2>Big Bash League Career Batting and Fielding</h2>
        """
        total, formats = profile_t20_total(
            html, "Joel Curtis",
            "https://cricketarchive.com/Archive/Players/2283/2283608/2283608.html",
        )
        self.assertEqual(total, 7)
        self.assertEqual(formats, {"T20": 7})

    def test_joel_curtis_short_career_audit_accepts_verified_cricbuzz_scorecards(self):
        name = "Joel Curtis"
        profile_url = "https://cricketarchive.com/Archive/Players/2283/2283608/2283608.html"
        profile_html = """
        <h1>Joel Curtis</h1>
        <h2>Twenty20 Career Batting and Fielding (2025/26-2026/27)</h2>
        <table><tr><td>Perth Scorchers</td><td>7</td><td>5</td><td>0</td><td>35</td></tr></table>
        <h2>Big Bash League Career Batting and Fielding</h2>
        """
        player = {"name": name, "recent_matches": []}
        for i in range(7):
            match_id = f"ca_fixture_{40740 + i}"
            source = f"https://apiv2.cricket.com.au/web/views/scorecard?fixtureId={40740 + i}"
            page = source
            row = {
                "date": f"2026-12-{20 + i:02d}", "opponent": "Team B",
                "format": "T20", "gender": "male", "match_id": match_id,
                "source": source, "source_url": page, "sources": [page],
                "batting": {"runs": 7}, "bowling": {"status": "did_not_bowl"},
            }
            attach_scorecard_evidence(
                row, name, "cricket_australia", f"scorecard-{40740 + i}".encode(),
            )
            player["recent_matches"].append(row)

        def fake_fetch(url):
            if url == profile_url:
                return profile_html.encode()
            return f"<html>{name} official scorecard</html>".encode()

        with patch("scripts.audit_advancecricket_short_careers.fetch", side_effect=fake_fetch):
            changed, message = audit_player(player, "2027-01-02")
        self.assertTrue(changed, message)
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertEqual(player["history_career_coverage"]["career_t20_appearances"], 7)
        self.assertTrue(validate_player_history_coverage(player)[0])

    def test_audit_falls_back_to_exact_cricbuzz_profile_career_table(self):
        name = "Hugo Burdon"
        player = {"name": name, "recent_matches": []}
        for i in range(5):
            fixture_id = 40800 + i
            url = f"https://apiv2.cricket.com.au/web/views/scorecard?fixtureId={fixture_id}"
            row = {
                "date": f"2026-12-{10 + i:02d}", "opponent": f"Opponent {i}",
                "format": "T20", "gender": "male", "match_id": f"ca_fixture_{fixture_id}",
                "source": url, "sources": [url],
                "batting": {"runs": 8 + i}, "bowling": {"status": "did_not_bowl"},
            }
            player["recent_matches"].append(
                attach_scorecard_evidence(row, name, "cricket_australia", f"scorecard-{fixture_id}".encode())
            )
        advance_url = "https://cricprism.com/cricket-players/p_106428/hugo-burdon"
        career_html = """
        <html><h1>Hugo Burdon</h1>
        <table><tr><th>Test</th><th>ODI</th><th>T20</th><th>IPL</th></tr>
        <tr><td>Matches</td><td>0</td><td>5</td><td>0</td></tr></table></html>
        """
        def audit_fetch(url):
            if url == advance_url:
                return b"<html><h1>Hugo Burdon</h1><p>Player profile</p></html>"
            return f"<html>{name} official scorecard</html>".encode()
        with patch("scripts.audit_advancecricket_short_careers.fetch", side_effect=audit_fetch), \
             patch("scripts.fetch_cricbuzz_player_histories.fetch", return_value=career_html):
            changed, message = audit_player(player, "2027-01-02")
        self.assertTrue(changed, message)
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertEqual(player["history_career_coverage"]["career_t20_appearances"], 5)
        self.assertIn("cricbuzz.com/profiles/54210/hugo-burdon", player["history_career_coverage"]["evidence"][1]["source_url"])
        self.assertTrue(validate_player_history_coverage(player)[0])

    def test_profile_t20_total_reads_cricprism_bbl_and_t20_leagues(self):
        html = """
        <html><h1>Hugo Burdon</h1>
        <table><tr><th>Format</th><th>Matches</th><th>Innings</th></tr>
        <tr><td>BBL</td><td>5</td><td>5</td></tr>
        <tr><td>T20 leagues</td><td>3</td><td>3</td></tr></table></html>
        """
        total, counts = profile_t20_total(
            html, "Hugo Burdon",
            "https://cricprism.com/cricket-players/p_106428/hugo-burdon",
        )
        self.assertEqual(total, 8)
        self.assertEqual(counts, {"BBL": 5, "T20 LEAGUES": 3})

    def test_profile_t20_total_reads_statz_competition_matches(self):
        html = """
        <html><h1>Will Malajczuk</h1>
        <table><tr><th>Competition</th><th>Team</th><th>Season</th><th>M</th><th>Runs</th></tr>
        <tr><td>Big Bash League</td><td>PS</td><td>2026/2027</td><td>4</td><td>50</td></tr>
        </table></html>
        """
        total, counts = profile_t20_total(
            html, "Will Malajczuk",
            "https://statz.ai/cricket/players/will-malajczuk/t20",
        )
        self.assertEqual(total, 4)
        self.assertEqual(counts, {"T20": 4})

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
        for row in player["recent_matches"]:
            fixture_id = row["match_id"].removeprefix("ca_fixture_")
            attach_scorecard_evidence(row, player["name"], "cricket_australia", ("scorecard-" + fixture_id).encode())
        attach_scorecard_evidence(
            player["recent_matches"][0], "Will Malajczuk", "cricket_australia",
            b"official scorecard bytes for fixture 40731",
        )
        valid_record, verification_reason = verify_record(
            player["recent_matches"][0], "Will Malajczuk",
        )
        self.assertTrue(valid_record, verification_reason)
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
        for row in player["recent_matches"]:
            fixture_id = row["match_id"].split(":", 1)[1]
            attach_scorecard_evidence(row, player["name"], "cricclubs", ("ntd-" + fixture_id).encode())
        profile_url = "https://cricprism.com/cricket-players/p_100570/albert-esterhuysen"
        def fake_fetch(url):
            if url == profile_url:
                return b"<p>Albert Esterhuysen</p><p>In T20L, Albert Esterhuysen has played 4 matches.</p>"
            return b"<html>Albert Esterhuysen Top End T20 scorecard</html>"
        with patch("scripts.audit_advancecricket_short_careers.fetch", side_effect=fake_fetch):
            changed, message = audit_player(player, "2026-12-30")
        self.assertTrue(changed, message)
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertTrue(validate_player_history_coverage(player)[0])

    def test_audit_accepts_pcb_official_scorecards_for_albert_short_career(self):
        name = "Albert Esterhuysen"
        player = {"name": name, "recent_matches": []}
        for i in range(4):
            match_id = 36193 + i
            url = f"https://www.pcb.com.pk/match_detail.php?match_id={match_id}"
            row = {
                "date": f"2025-08-{15 + i:02d}", "opponent": f"Opponent {i}",
                "format": "T20", "gender": "male", "match_id": f"pcb_top_end_{match_id}",
                "source": url, "sources": [url],
                "batting": {"status": "did_not_bat"}, "bowling": {"wickets": 1},
            }
            player["recent_matches"].append(
                attach_scorecard_evidence(row, name, "pcb", f"pcb-scorecard-{match_id}".encode())
            )
        profile_url = "https://advancecricket.com/player/albert-esterhuysen/64278686"
        def fake_fetch(url):
            if url == profile_url:
                return b"<html><h1>Albert Esterhuysen</h1><table><tr><th>Format</th><th>Matches</th></tr><tr><td>T20 leagues</td><td>4</td></tr></table></html>"
            return b"<html>Albert Esterhuysen official PCB scorecard</html>"
        with patch("scripts.audit_advancecricket_short_careers.fetch", side_effect=fake_fetch):
            changed, message = audit_player(player, "2027-01-02")
        self.assertTrue(changed, message)
        self.assertEqual(player["history_career_coverage"]["career_t20_appearances"], 4)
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
            row = {
                "date": date, "opponent": "Opponent", "format": "T20", "gender": "male",
                "match_id": f"ca_fixture_{fixture_id}", "source": url, "sources": [url],
                "batting": {"runs": 10}, "bowling": {"status": "did_not_bowl"},
            }
            records.append(attach_scorecard_evidence(row, name, "cricket_australia", excerpt.encode()))
        player = {"name": name, "recent_matches": records}
        with patch("scripts.audit_advancecricket_short_careers.fetch", side_effect=RuntimeError("offline")):
            changed, message = audit_player(player, "2026-12-30", snapshot=snapshot)
        self.assertTrue(changed, message)
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertEqual(player["history_career_coverage"]["career_t20_appearances"], 2)
        self.assertEqual(player["history_career_coverage"]["evidence"][0]["retrieved_at"], snapshot["retrieved_at"])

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
        for row in player["recent_matches"]:
            attach_scorecard_evidence(
                row, player["name"], "cricket_australia", b"one verified scorecard",
            )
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
