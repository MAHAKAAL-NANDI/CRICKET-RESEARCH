import unittest

from scripts.history_verification import build_verification, verify_record
from scripts.fetch_pcb_top_end_histories import merge_player, parse_scorecard


SCORECARD = """
<table><tbody>
<tr><td><strong>Toss</strong></td><td>Perth Scorchers, who chose to field</td><td><strong>Series</strong></td><td>Top End T20</td></tr>
<tr><td><strong>Umpires</strong></td><td>Officials</td><td><strong>Match Date</strong></td><td>15 Aug 2024</td></tr>
<tr><td><strong>Match Referee</strong></td><td></td><td><strong>Ground</strong></td><td>Gardens Oval, Darwin</td></tr>
</tbody></table>
<table><tbody>
<tr><th colspan="3"><h4>Adelaide Strikers Innings</h4></th><th>R</th><th>M</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr>
<tr><td>1</td><td>Josh Kann</td><td>c Joel Curtis b Bryce Jackson</td><td><strong>0</strong></td><td>0</td><td>5</td><td>0</td><td>0</td><td>0.00</td></tr>
<tr><td>2</td><td>Jordan Buckingham</td><td>Did not bat</td><td></td><td></td><td></td><td></td><td></td><td></td></tr>
</tbody></table>
<table><tbody>
<tr><th><h4>Bowling</h4></th><th>Overs</th><th>Maidens</th><th>Runs</th><th>Wickets</th><th>Wides</th><th>No balls</th></tr>
<tr><td>Bryce Jackson</td><td>4.0</td><td>0</td><td>36</td><td>3</td><td>2</td><td>0</td></tr>
<tr><td>Corey Rocchiccioli</td><td>3.0</td><td>0</td><td>22</td><td>1</td><td>0</td><td>0</td></tr>
<tr><td>Albert Esterhuysen</td><td>4.0</td><td>0</td><td>18</td><td>1</td><td>0</td><td>0</td></tr>
</tbody></table>
<table><tbody>
<tr><th colspan="3"><h4>Perth Scorchers Innings</h4></th><th>R</th><th>M</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr>
<tr><td>1</td><td>Bryce Jackson</td><td>Did not bat</td><td></td><td></td><td></td><td></td><td></td><td></td></tr>
<tr><td>2</td><td>Corey Rocchiccioli</td><td>not out</td><td><strong>8</strong></td><td>0</td><td>5</td><td>1</td><td>0</td><td>160.00</td></tr>
</tbody></table>
"""


class PcbTopEndHistoryTests(unittest.TestCase):
    def test_parses_batting_bowling_and_did_not_bat(self):
        wanted = {"bryce jackson", "corey rocchiccioli", "jordan buckingham", "albert esterhuysen"}
        url = "https://www.pcb.com.pk/tournament/match/35669.html"
        rows = parse_scorecard(SCORECARD, url, wanted, "2026-12-26")
        self.assertEqual(rows["bryce jackson"]["opponent"], "Adelaide Strikers")
        self.assertEqual(rows["bryce jackson"]["bowling"]["wickets"], 3)
        self.assertEqual(rows["bryce jackson"]["batting"]["status"], "did_not_bat")
        self.assertEqual(rows["corey rocchiccioli"]["batting"]["runs"], 8)
        self.assertEqual(rows["corey rocchiccioli"]["bowling"]["wickets"], 1)
        self.assertEqual(rows["jordan buckingham"]["batting"]["status"], "did_not_bat")
        self.assertEqual(rows["albert esterhuysen"]["batting"]["status"], "did_not_bat")
        self.assertEqual(rows["albert esterhuysen"]["bowling"]["wickets"], 1)

    def test_excludes_no_result_abandoned_and_dls_scorecards(self):
        for marker in ("No Result", "Match Abandoned", "DLS method"):
            with self.subTest(marker=marker):
                rows = parse_scorecard(
                    SCORECARD + f"<p>{marker}</p>",
                    "https://www.pcb.com.pk/match_detail.php?match_id=35669",
                    {"bryce jackson"}, "2026-12-26",
                )
                self.assertEqual(rows, {})

    def test_excludes_future_and_non_two_innings_cards(self):
        rows = parse_scorecard(SCORECARD, "https://www.pcb.com.pk/match/35669.html",
                               {"bryce jackson"}, "2024-08-15")
        self.assertEqual(rows, {})

    def test_official_pcb_scorecard_replaces_verified_cricsheet_duplicate(self):
        player = {
            "name": "Albert Esterhuysen",
            "recent_matches": [{
                "date": "2025-08-15", "opponent": "Adelaide Strikers",
                "format": "T20", "gender": "male", "match_id": "1545514",
                "source": "https://cricsheet.org/downloads/all_json.zip",
                "source_url": "https://cricsheet.org/downloads/all_json.zip",
                "source_name": "Cricsheet T20 archive",
                "match_date": "2025-08-15",
                "fetched_at": "2026-12-29T10:00:00+00:00",
                "batting": {"status": "did_not_bat"},
                "bowling": {"wickets": 1, "runs": 18, "overs": "4.0"},
            }],
        }
        player["recent_matches"][0]["verification"] = build_verification(
            "cricsheet", player["recent_matches"][0]["source"],
            b'{"match_id":"1545514"}', "2026-12-29T10:00:00+00:00",
            player["recent_matches"][0], "Albert Esterhuysen",
        )
        fresh = {
            "date": "2025-08-15", "match_date": "2025-08-15",
            "opponent": "Adelaide Strikers", "format": "T20", "gender": "male",
            "match_id": "pcb_top_end_36199",
            "source": "https://www.pcb.com.pk/match_detail.php?match_id=36199",
            "source_url": "https://www.pcb.com.pk/match_detail.php?match_id=36199",
            "source_name": "Pakistan Cricket Board official scorecard",
            "player_name": "Albert Esterhuysen",
            "fetched_at": "2026-12-29T10:00:00+00:00",
            "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 1, "runs": 18, "overs": "4.0"},
        }
        raw = b"official PCB scorecard for Albert Esterhuysen"
        fresh["verification"] = build_verification(
            "pcb", fresh["source"], raw, fresh["fetched_at"], fresh,
            "Albert Esterhuysen",
        )
        merge_player(player, [fresh])
        self.assertEqual(len(player["recent_matches"]), 1)
        self.assertEqual(player["recent_matches"][0]["match_id"], "pcb_top_end_36199")
        self.assertTrue(verify_record(player["recent_matches"][0], "Albert Esterhuysen")[0])

    def test_merges_same_match_without_duplicate_and_keeps_source(self):
        player = {"recent_matches": [{
            "date": "2024-08-15", "opponent": "Adelaide Strikers",
            "source": "https://cricsheet.org/match/1",
            "batting": {"status": "did_not_bat"},
            "bowling": {"status": "did_not_bowl"},
        }]}
        fresh = {
            "date": "2024-08-15", "opponent": "Adelaide Strikers",
            "source": "https://www.pcb.com.pk/match/35669.html",
            "sources": ["https://www.pcb.com.pk/match/35669.html"],
            "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 3, "runs": 36},
        }
        merge_player(player, [fresh])
        self.assertEqual(len(player["recent_matches"]), 1)
        self.assertEqual(player["recent_matches"][0]["bowling"]["wickets"], 3)
        self.assertIn("https://www.pcb.com.pk/match/35669.html",
                      player["recent_matches"][0]["sources"])


if __name__ == "__main__":
    unittest.main()
