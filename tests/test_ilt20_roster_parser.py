import unittest

from scripts.fetch_match_squads import _PlayerImages

class ILT20RosterParserTests(unittest.TestCase):
    def test_only_player_images_are_collected_and_names_are_deduplicated(self):
        html = """
        <img alt="ABU DHABI KNIGHT RIDERS" src="/assets/3986_.png">
        <img alt="FINN ALLEN" src="/uploads/4847_player.png">
        <img alt="New Zealand" src="/assets/flags/new-zealand.png">
        <img alt="JASON HOLDER" src="https://dz8zbd8amw7pd.cloudfront.net/ILT20/feeds/PlayerImage/2633.png">
        <img alt="FINN ALLEN" src="/uploads/4847_player.png">
        <img alt="HEAD COACH" src="/assets/silhouette.png">
        """
        parser = _PlayerImages()
        parser.feed(html)
        self.assertEqual(parser.names, ["Finn Allen", "Jason Holder", "Finn Allen"])

if __name__ == "__main__":
    unittest.main()
