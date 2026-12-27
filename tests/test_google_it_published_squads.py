import json
import tempfile
import unittest
from pathlib import Path

from scripts.google_it.published_squad_collector import collect_published_squads


PLAYER_WORDS = (
    "One", "Two", "Three", "Four", "Five", "Six",
    "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
)


def roster_html(team, suffix):
    names = [f"{suffix} Player {word}" for word in PLAYER_WORDS]
    items = "".join(f"<li>{name}</li>" for name in names)
    return f"<html><h1>{team} full squad announcement</h1><ul>{items}</ul></html>"


class GoogleItSquadHistoryBridgeTests(unittest.TestCase):
    def test_candidate_roster_is_bridged_to_history_input_without_claiming_verified(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "fixture.json"
            research = Path(temp) / "research.json"
            url_a = "https://www.espncricinfo.com/team-a/squad"
            url_b = "https://www.icc-cricket.com/team-b/squad"
            fixture.write_text(json.dumps({"target_match": {
                "team_1": "Team Alpha", "team_2": "Team Beta", "date": "2026-12-28"
            }}), encoding="utf-8")
            research.write_text(json.dumps({
                "google_it_section_search_ledger": {
                    "published_squads": {"candidate_urls": [url_a, url_b]}
                },
                "teams": [{
                    "name": "Team Alpha",
                    "players": [{
                        "name": "Alpha Player One",
                        "recent_matches": [{"date": "2026-12-01", "source": "https://source.example"}],
                    }],
                }],
            }), encoding="utf-8")
            pages = {
                url_a: roster_html("Team Alpha", "Alpha"),
                url_b: roster_html("Team Beta", "Beta"),
            }
            result = collect_published_squads(
                fixture, research,
                searcher=lambda _url: "<html></html>",
                fetcher=lambda url: pages[url],
            )
            stored = json.loads(research.read_text(encoding="utf-8"))
            alpha = next(team for team in stored["teams"] if team["name"] == "Team Alpha")
            beta = next(team for team in stored["teams"] if team["name"] == "Team Beta")
            alpha_player = next(player for player in alpha["players"] if player["name"] == "Alpha Player One")
            self.assertEqual(alpha_player["recent_matches"][0]["date"], "2026-12-01")
            self.assertEqual(len(alpha["players"]), 12)
            self.assertEqual(len(beta["players"]), 12)
            self.assertEqual(len(stored["published_squads"]["Team Alpha"]["players"]), 12)
            self.assertEqual(len(stored["published_squads"]["Team Beta"]["players"]), 12)
            self.assertNotIn("Team Alpha full squad announcement", stored["published_squads"]["Team Alpha"]["players"])
            self.assertNotIn("Team Beta full squad announcement", stored["published_squads"]["Team Beta"]["players"])
            self.assertFalse(stored["published_squads"]["Team Alpha"]["verified"])
            self.assertFalse(stored["published_squads"]["Team Beta"]["verified"])
            self.assertEqual(result["exit_code"], 1)


if __name__ == "__main__":
    unittest.main()
