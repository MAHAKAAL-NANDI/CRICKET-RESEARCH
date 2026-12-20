import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fetch_match_squads.py"
SPEC = importlib.util.spec_from_file_location("fetch_match_squads", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FetchMatchSquadsContractTests(unittest.TestCase):
    def test_public_schedule_imports_matching_published_squads_and_resets_xi(self):
        kickoff = datetime.now(timezone.utc) + timedelta(days=1)
        kickoff_text = kickoff.strftime("%b %d, %H:%M")
        schedule = (
            '<a href="/live-cricket-scores/167471/prs-vs-hbh-test" '
            'title="Perth Scorchers vs Hobart Hurricanes, 7th Match">fixture</a>'
        )
        detail = (
            f"<p>Match starts at {kickoff_text} GMT</p>"
            "<p>Venue: Perth Stadium, Perth</p>"
            "<p>Squads: Perth Scorchers Squad: Aaron Hardie, Ashton Turner, Jhye Richardson "
            "Hobart Hurricanes Squad: Tim David, Ben McDermott, Adam Zampa</p>"
            "<h2>FEATURED VIDEOS</h2>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "research.json"
            data_path.write_text(json.dumps({
                "target_match": {"team_1": "Old Team", "team_2": "Other Team", "date": "2026-01-01"},
                "official_playing_xi": {"status": "confirmed", "target_match_key": "old"}
            }), encoding="utf-8")
            with patch.object(MODULE, "DATA", data_path), patch.object(
                MODULE, "fetch", side_effect=[schedule, detail]
            ):
                MODULE.main()
            saved = json.loads(data_path.read_text(encoding="utf-8"))
        match = saved["target_match"]
        self.assertEqual(match["team_1"], "Perth Scorchers")
        self.assertEqual(match["team_2"], "Hobart Hurricanes")
        self.assertEqual(match["venue"], "Perth Stadium, Perth")
        self.assertEqual(saved["squad_source"]["status"], "published_match_squads")
        self.assertEqual([p["name"] for p in saved["teams"][0]["players"]],
                         ["Aaron Hardie", "Ashton Turner", "Jhye Richardson"])
        self.assertEqual([p["name"] for p in saved["teams"][1]["players"]],
                         ["Tim David", "Ben McDermott", "Adam Zampa"])
        self.assertEqual(saved["official_playing_xi"]["status"], "unconfirmed")

    def test_second_squad_stops_before_repeated_first_team_squad_block(self):
        text = (
            "Squads: Team A Squad: A1, A2, A3 "
            "Team B Squad: B1, B2, B3 "
            "Team A Squad: A1, A2, A3"
        )
        squads = MODULE.parse_squads(text, ["Team A", "Team B"])
        self.assertEqual(squads, [["A1", "A2", "A3"], ["B1", "B2", "B3"]])

    def test_missing_published_squads_fails_closed(self):
        with self.assertRaises(RuntimeError):
            MODULE.parse_squads("Match starts at Dec 21, 08:15 GMT", ["Team A", "Team B"])

    def test_match_centre_timestamp_is_required(self):
        with self.assertRaises(RuntimeError):
            MODULE.parse_match_date("Tomorrow 8:15 AM", datetime.now(timezone.utc))

    def test_schedule_parser_extracts_only_match_centre_links(self):
        html = (
            '<a href="/live-cricket-scores/123/team-a-vs-team-b" '
            'title="Team A vs Team B, Final">A vs B</a>'
            '<a href="/cricket-series/123/series" title="Team A vs Team B">Series</a>'
        )
        parsed = MODULE.parse_page(html)
        self.assertEqual(len(parsed.links), 1)
        self.assertIn("/live-cricket-scores/123/", parsed.links[0]["href"])


if __name__ == "__main__":
    unittest.main()
