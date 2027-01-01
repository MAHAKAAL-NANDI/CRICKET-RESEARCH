import unittest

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
<tr><td>Michael Archer</td><td>2.0</td><td>0</td><td>14</td><td>1</td><td>0</td><td>0</td></tr>
<tr><td>Corey Rocchiccioli</td><td>3.0</td><td>0</td><td>22</td><td>1</td><td>0</td><td>0</td></tr>
</tbody></table>
<table><tbody>
<tr><th colspan="3"><h4>Perth Scorchers Innings</h4></th><th>R</th><th>M</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr>
<tr><td>1</td><td>Bryce Jackson</td><td>Did not bat</td><td></td><td></td><td></td><td></td><td></td><td></td></tr>
<tr><td>2</td><td>Corey Rocchiccioli</td><td>not out</td><td><strong>8</strong></td><td>0</td><td>5</td><td>1</td><td>0</td><td>160.00</td></tr>
</tbody></table>
"""


class PcbTopEndHistoryTests(unittest.TestCase):
    def test_parses_batting_bowling_and_did_not_bat(self):
        wanted = {"bryce jackson", "corey rocchiccioli", "jordan buckingham", "michael archer"}
        url = "https://www.pcb.com.pk/tournament/match/35669.html"
        rows = parse_scorecard(SCORECARD, url, wanted, "2026-12-26")
        self.assertEqual(rows["bryce jackson"]["opponent"], "Adelaide Strikers")
        self.assertEqual(rows["bryce jackson"]["bowling"]["wickets"], 3)
        self.assertEqual(rows["bryce jackson"]["batting"]["status"], "did_not_bat")
        self.assertEqual(rows["corey rocchiccioli"]["batting"]["runs"], 8)
        self.assertEqual(rows["corey rocchiccioli"]["bowling"]["wickets"], 1)
        self.assertEqual(rows["jordan buckingham"]["batting"]["status"], "did_not_bat")
        self.assertEqual(rows["michael archer"]["batting"]["status"], "did_not_bat")
        self.assertEqual(rows["michael archer"]["bowling"]["wickets"], 1)
        self.assertTrue(rows["michael archer"]["source_url"].startswith("https://www.pcb.com.pk/"))
        self.assertTrue(rows["michael archer"]["fetched_at"])
        self.assertEqual(rows["michael archer"]["match_date"], "2024-08-15")

    def test_excludes_future_and_non_two_innings_cards(self):
        rows = parse_scorecard(SCORECARD, "https://www.pcb.com.pk/match/35669.html",
                               {"bryce jackson"}, "2024-08-15")
        self.assertEqual(rows, {})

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
