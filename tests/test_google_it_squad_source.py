import unittest
from unittest.mock import patch

from scripts.google_it_squad_source import (
    SquadPageParser, apply_verified_squads, fixture_page_matches,
    seed_fixture_squad_source_candidates, verify_candidate, verify_google_squad_candidates,
)
from scripts import fetch_match_squads
from scripts.google_it_gap_fill import _valid_squad


def squad_html():
    parts = [
        "<html><head><title>Team A vs Team B T20 League - 28 December 2026</title></head><body>",
        "<h1>Team A vs Team B</h1><p>T20 League 28 December 2026 Ground</p>",
        "<h3>Team A</h3>",
    ]
    for i in range(11):
        parts.append(f'<a href="/profiles/{i}/player-a-{i}">Alpha Player {i}</a>')
    parts.append("<h3>Team B</h3>")
    for i in range(11):
        parts.append(f'<a href="/profiles/{i+20}/player-b-{i}">Beta Player {i}</a>')
    parts.append("</body></html>")
    return "".join(parts)


def cricbuzz_two_column_html():
    parts = [
        "<html><head><title>Brisbane Heat vs Adelaide Strikers, 15th Match, Big Bash League 2026-27 - Squads</title></head><body>",
        "<div><span>Series:</span> Big Bash League 2026-27</div>",
        "<div><span>Venue:</span> The Gabba, Brisbane</div>",
        '<img alt="brisbane-heat"><img alt="brisbane-heat"><img alt="adelaide-strikers"><img alt="adelaide-strikers">',
        "<h1>BRH</h1><h1>ADS</h1><h1>Squad</h1><div class='w-full flex'>",
        "<div class='w-1/2'>",
    ]
    for i in range(14):
        parts.append(f'<a href="https://www.cricbuzz.com/profiles/{i}/player-a-{i}"><span>Alpha Player {i}</span><span>(C)</span><div>Bowling Allrounder</div></a>')
    parts.append("</div><div class='w-1/2'>")
    for i in range(14):
        parts.append(f'<a href="https://www.cricbuzz.com/profiles/{i+20}/player-b-{i}"><span>Beta Player {i}</span><span>(WK)</span><div>WK-Batter</div></a>')
    parts.append("</div></div></body></html>")
    return "".join(parts)


class FakeHeaders(dict):
    def get_content_charset(self):
        return "utf-8"


class FakeResponse:
    status = 200
    headers = FakeHeaders({"Content-Type": "text/html; charset=utf-8"})

    def __init__(self, body, final_url="https://www.cricbuzz.com/cricket-match-squads/123"):
        self.body = body.encode("utf-8")
        self.final_url = final_url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def geturl(self):
        return self.final_url

    def read(self, size=-1):
        return self.body[:size]


class GoogleSquadSourceTests(unittest.TestCase):
    def setUp(self):
        self.target = {
            "team_1": "Team A", "team_2": "Team B",
            "date": "2026-12-28", "competition": "T20 League", "venue": "Ground",
            "format": "T20", "gender": "male",
        }

    def test_extracts_only_team_labelled_profile_links_after_fixture_match(self):
        html = squad_html()
        parser = SquadPageParser()
        parser.feed(html)
        self.assertEqual(len(parser.profile_rows), 22)
        with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                   return_value=FakeResponse(html)):
            result = verify_candidate({
                "team": "Team A",
                "url": "https://www.cricbuzz.com/cricket-match-squads/123",
            }, self.target)
        self.assertEqual(len(result["players"]), 11)
        self.assertEqual(result["players"][0], "Alpha Player 0")
        self.assertEqual(result["status"], "verified_published_squad")
        self.assertEqual(result["fixture_match"], "both teams, venue and exact date/provider match ID matched; competition corroborated")

    def test_parses_real_cricbuzz_two_column_rosters_using_team_logo_alts_and_match_id(self):
        html = cricbuzz_two_column_html()
        target = {
            **self.target,
            "team_1": "Brisbane Heat",
            "team_2": "Adelaide Strikers",
            "venue": "The Gabba, Brisbane, Australia",
            "competition": "Big Bash League 2026-27",
            "cricbuzz_match_id": "167537",
        }
        with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                   return_value=FakeResponse(html, "https://www.cricbuzz.com/cricket-match-squads/167537/brh-vs-ads-15th-match")):
            first = verify_candidate({
                "team": "Brisbane Heat",
                "url": "https://www.cricbuzz.com/cricket-match-squads/167537/brh-vs-ads-15th-match",
            }, target)
            second = verify_candidate({
                "team": "Adelaide Strikers",
                "url": "https://www.cricbuzz.com/cricket-match-squads/167537/brh-vs-ads-15th-match",
            }, target)
        self.assertEqual(len(first["players"]), 14)
        self.assertEqual(len(second["players"]), 14)
        self.assertEqual(first["players"][0], "Alpha Player 0")
        self.assertEqual(second["players"][0], "Beta Player 0")
        self.assertIn("provider match ID", first["fixture_match"])

    def test_rejects_wrong_fixture_date_even_when_both_teams_match(self):
        wrong = squad_html().replace("28 December 2026", "27 December 2026")
        with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                   return_value=FakeResponse(wrong)):
            with self.assertRaisesRegex(ValueError, "exact fixture date"):
                verify_candidate({
                    "team": "Team A",
                    "url": "https://www.cricbuzz.com/cricket-match-squads/123",
                }, self.target)

    def test_rejects_redirect_outside_approved_cricket_domains(self):
        with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                   return_value=FakeResponse(squad_html(), "https://example.com/redirect")):
            with self.assertRaisesRegex(ValueError, "redirected outside"):
                verify_candidate({
                    "team": "Team A",
                    "url": "https://www.cricbuzz.com/cricket-match-squads/123",
                }, self.target)

    def test_rejects_roster_without_team_heading_attribution(self):
        html = squad_html().replace("<h3>Team A</h3>", "<h3>Players</h3>")
        with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                   return_value=FakeResponse(html)):
            with self.assertRaisesRegex(ValueError, "found 0/11-30"):
                verify_candidate({
                    "team": "Team A",
                    "url": "https://www.cricbuzz.com/cricket-match-squads/123",
                }, self.target)

    def test_end_to_end_fixture_url_fetch_verify_and_load_full_published_squads(self):
        import json
        import tempfile
        from pathlib import Path

        target = {
            "team_1": "Brisbane Heat", "team_2": "Adelaide Strikers",
            "date": "2026-12-28", "time": "1:45 PM IST",
            "venue": "The Gabba, Brisbane, Australia",
            "competition": "Big Bash League 2026-27",
            "format": "T20", "gender": "male", "cricbuzz_match_id": "167537",
        }
        source = "https://www.cricbuzz.com/cricket-match-squads/167537/brh-vs-ads-15th-match"
        fixture = {
            "target_match": {**target, "cricbuzz_squad_url": source},
            "squad_source": source,
            "squad_sources": {"Brisbane Heat": source, "Adelaide Strikers": source},
            "squads": {},
            "player_roles": {},
        }
        research = {
            "target_match": dict(target),
            "teams": [],
            "official_playing_xi": {"status": "unconfirmed", "teams": {}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            data_dir.mkdir()
            fixture_path = data_dir / "fixture.json"
            research_path = data_dir / "research.json"
            fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
            research_path.write_text(json.dumps(research), encoding="utf-8")
            research = seed_fixture_squad_source_candidates(research, fixture)
            with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                       return_value=FakeResponse(
                           cricbuzz_two_column_html(),
                           "https://www.cricbuzz.com/cricket-match-squads/167537/brh-vs-ads-15th-match",
                       )):
                research = verify_google_squad_candidates(research)
            self.assertEqual(research["google_squad_verification_status"], "complete")
            research_path.write_text(json.dumps(research), encoding="utf-8")
            with patch.object(fetch_match_squads, "DATA", research_path), \
                 patch.object(fetch_match_squads, "FIXTURE", fixture_path):
                fetch_match_squads.main()
            loaded = json.loads(research_path.read_text(encoding="utf-8"))
            self.assertTrue(_valid_squad(loaded))
            self.assertEqual([len(team["players"]) for team in loaded["teams"]], [14, 14])
            self.assertEqual(loaded["published_squads"]["verification"]["Brisbane Heat"]["status"],
                             "verified_published_squad")

    def test_fixture_configured_squad_urls_are_candidates_not_automatically_trusted(self):
        data = {"target_match": self.target}
        fixture = {
            "target_match": {"cricbuzz_squad_url": "https://www.cricbuzz.com/cricket-match-squads/123"},
            "squad_source": "https://www.cricbuzz.com/cricket-match-squads/123",
            "squad_sources": {
                "Team A": "https://www.cricbuzz.com/cricket-match-squads/123",
                "Team B": "https://www.cricbuzz.com/cricket-match-squads/123",
            },
            "squads": {"Team A": ["manually supplied name"]},
        }
        result = seed_fixture_squad_source_candidates(data, fixture)
        self.assertEqual(len(result["google_squad_source_candidates"]), 2)
        self.assertTrue(all(row["status"] == "candidate_not_verified"
                            for row in result["google_squad_source_candidates"]))
        self.assertTrue(all(row["fixture_key"] == "Team A|Team B|2026-12-28|Ground"
                            for row in result["google_squad_source_candidates"]))

    def test_two_verified_squads_are_bound_to_fixture_and_preserve_evidence(self):
        verified = {}
        for team, prefix in (("Team A", "Alpha"), ("Team B", "Beta")):
            verified[team] = {
                "team": team, "players": [f"{prefix} Player {i}" for i in range(11)],
                "source_url": f"https://www.cricbuzz.com/cricket-match-squads/{team[-1]}",
                "retrieved_at": "2026-12-28T00:00:00+00:00",
                "content_sha256": "a" * 64, "status": "verified_published_squad",
                "fixture_key": "Team A|Team B|2026-12-28|Ground",
            }
        data = {"target_match": self.target}
        result = apply_verified_squads(data, verified)
        self.assertEqual(result["google_squad_verification_status"], "complete")
        self.assertEqual(len(result["google_verified_squads"]["Team A"]), 11)
        self.assertEqual(result["google_verified_squad_sources"]["Team B"]["content_sha256"], "a" * 64)

    def test_partial_verified_team_is_saved_and_not_refetched_while_other_team_retries(self):
        data = {
            "target_match": self.target,
            "google_squad_source_candidates": [
                {"team": "Team A", "url": "https://www.cricbuzz.com/cricket-match-squads/123",
                 "fixture_key": "Team A|Team B|2026-12-28|Ground"},
                {"team": "Team B", "url": "https://example.com/not-a-cricket-source",
                 "fixture_key": "Team A|Team B|2026-12-28|Ground"},
            ],
        }
        with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                   return_value=FakeResponse(squad_html())) as fetch:
            first = verify_google_squad_candidates(data)
        self.assertEqual(first["google_squad_verification_status"], "pending")
        self.assertIn("Team A", first["google_verified_squad_sources"])
        self.assertNotIn("Team B", first["google_verified_squad_sources"])
        self.assertEqual(fetch.call_count, 1)

        first["google_squad_source_candidates"][1]["url"] = "https://www.cricbuzz.com/cricket-match-squads/123"
        with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                   return_value=FakeResponse(squad_html())) as fetch:
            second = verify_google_squad_candidates(first)
        self.assertEqual(second["google_squad_verification_status"], "complete")
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(set(second["google_verified_squads"]), {"Team A", "Team B"})

    def test_google_candidates_are_fetched_and_rejected_or_verified_not_trusted_as_snippets(self):
        html = squad_html()
        data = {
            "target_match": self.target,
            "google_squad_source_candidates": [
                {"team": "Team A", "url": "https://www.cricbuzz.com/cricket-match-squads/123", "fixture_key": "Team A|Team B|2026-12-28|Ground"},
                {"team": "Team B", "url": "https://www.cricbuzz.com/cricket-match-squads/123", "fixture_key": "Team A|Team B|2026-12-28|Ground"},
            ],
        }
        with patch("scripts.google_it_squad_source.urllib.request.urlopen",
                   return_value=FakeResponse(html)):
            result = verify_google_squad_candidates(data)
        self.assertEqual(result["google_squad_verification_status"], "complete")
        self.assertTrue(all(item["status"] == "verified_published_squad"
                            for item in result["google_squad_source_candidates"]))
        self.assertTrue(all(item["verification"]["content_sha256"]
                            for item in result["google_squad_source_candidates"]))


if __name__ == "__main__":
    unittest.main()
