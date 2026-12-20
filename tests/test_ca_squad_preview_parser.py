import unittest

from scripts.fetch_match_squads import _parse_team_squad, _source_label

class CricketAustraliaSquadParserTests(unittest.TestCase):
    def test_normalizes_ca_team_name_suffix(self):
        self.assertEqual(_source_label("Melbourne Stars Men"), "Melbourne Stars")
        self.assertEqual(_source_label("India Women"), "India")

    def test_parses_full_published_match_squads_without_truncation(self):
        article = """
        <blockquote><p><strong>Melbourne Stars:</strong> Peter Siddle (c), Hilton Cartwright,
        Sam Harper, Liam Hatcher, Blake Macdonald, Glenn Maxwell, Hamish McKenzie,
        Todd Murphy, Craig Overton, Jamie Overton, Tom Rogers, Matthew Spoors,
        Paul Walter, Mac Wright</p><p><strong>Unchanged</strong></p></blockquote>
        <blockquote><p><strong>Brisbane Heat:</strong> Nathan McSweeney (c), Tom Balkin,
        Max Bryant, Bevon Jacobs, Spencer Johnson, Usman Khawaja, Matt Kuhnemann,
        Marnus Labuschagne, Jimmy Peirson, Tim Robinson, Gurinder Sandhu,
        Callum Vidler, Hugh Weibgen, Jack Wildermuth</p>
        <p><strong>Ins:</strong> Matthew Kuhnemann <strong>Outs:</strong> Oli Patterson</p></blockquote>
        """
        stars = _parse_team_squad(article, "Melbourne Stars")
        heat = _parse_team_squad(article, "Brisbane Heat")
        self.assertEqual(len(stars), 14)
        self.assertEqual(len(heat), 14)
        self.assertIn("Peter Siddle", stars)
        self.assertIn("Matthew Kuhnemann", heat)
        self.assertNotIn("Oli Patterson", heat)

    def test_rejects_short_or_duplicate_squad(self):
        short = "<blockquote><p>Team A: A, B, C, D, E, F, G, H, I, J</p></blockquote>"
        self.assertEqual(_parse_team_squad(short, "Team A"), [])
        duplicate = "<blockquote><p>Team A: A, B, C, D, E, F, G, H, I, J, A</p></blockquote>"
        self.assertEqual(_parse_team_squad(duplicate, "Team A"), [])

if __name__ == "__main__":
    unittest.main()
