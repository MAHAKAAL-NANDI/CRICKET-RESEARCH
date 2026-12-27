import json
import tempfile
import unittest
from pathlib import Path

from scripts.google_it.published_squad_collector import collect_published_squads


class PublishedSquadCorroborationTests(unittest.TestCase):
    def test_roster_is_verified_only_when_distinct_hosts_corroborate_names(self):
        teams = ("Team Alpha", "Team Beta")
        players = ["Player Name " + name for name in ("One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven")]
        urls = {
            team: [
                f"https://www.espncricinfo.com/{team.lower().replace(' ', '-')}-squad",
                f"https://www.icc-cricket.com/{team.lower().replace(' ', '-')}-squad",
            ]
            for team in teams
        }
        def searcher(_google_url):
            return "".join(f'<a href="{url}">squad source</a>' for team in teams for url in urls[team])

        def fetcher(url):
            team = next(team for team in teams if team.lower().replace(" ", "-") in url)
            roster = "".join(f"<li>{name}</li>" for name in players)
            return f"<html><h1>{team} published squad</h1><ul>{roster}</ul></html>"

        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "fixture.json"
            research = Path(directory) / "research.json"
            fixture.write_text(json.dumps({"target_match": {
                "team_1": teams[0], "team_2": teams[1], "date": "2026-12-29"
            }}), encoding="utf-8")
            research.write_text("{}", encoding="utf-8")
            result = collect_published_squads(fixture, research, searcher=searcher, fetcher=fetcher)
            saved = json.loads(research.read_text(encoding="utf-8"))

        self.assertEqual(result["status"], "complete_verified")
        for team in teams:
            squad = saved["published_squads"][team]
            self.assertTrue(squad["verified"])
            self.assertEqual(len(squad["players"]), 11)
            self.assertEqual(squad["verification_status"], "independently_corroborated_roster")
            self.assertEqual(len(set(squad["independent_verification"]["source_hosts"])), 2)

    def test_single_host_candidate_remains_unverified(self):
        team = "Team Alpha"
        players = ["Player Name " + name for name in ("One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven")]
        url = "https://www.espncricinfo.com/team-alpha-squad"
        def searcher(_google_url):
            return f'<a href="{url}">squad</a>'
        def fetcher(_url):
            return "<h1>Team Alpha squad</h1><ul>" + "".join(f"<li>{name}</li>" for name in players) + "</ul>"

        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "fixture.json"
            research = Path(directory) / "research.json"
            fixture.write_text(json.dumps({"target_match": {
                "team_1": team, "team_2": "Team Beta", "date": "2026-12-29"
            }}), encoding="utf-8")
            research.write_text("{}", encoding="utf-8")
            collect_published_squads(fixture, research, searcher=searcher, fetcher=fetcher)
            saved = json.loads(research.read_text(encoding="utf-8"))

        self.assertFalse(saved["published_squads"][team]["verified"])


if __name__ == "__main__":
    unittest.main()
