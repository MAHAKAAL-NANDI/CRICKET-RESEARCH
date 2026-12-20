import unittest

from scripts.poll_cricket_australia_playing_xi import collect_official_xi
from scripts.xi_validation import valid_source_url

class CricketAustraliaOfficialXITests(unittest.TestCase):
    def payload(self):
        return {
            "fixture": {
                "id": 40726,
                "tossResult": "Melbourne Stars won the toss",
                "tossDecision": "field",
                "xiAnnouncedAt": "2026-12-20T08:15:00Z",
                "homeTeam": {
                    "name": "Melbourne Stars Men",
                    "playingXI": [{"name": f"Stars Player {i}"} for i in range(1,12)]
                },
                "awayTeam": {
                    "name": "Brisbane Heat Men",
                    "playingXI": [{"name": f"Heat Player {i}"} for i in range(1,12)]
                }
            },
            "dataSupport": {"isReliableData": True}
        }

    def test_confirms_only_exact_eleven_with_explicit_timestamp_and_toss(self):
        result=collect_official_xi(self.payload(),["Melbourne Stars Men","Brisbane Heat Men"])
        self.assertIsNotNone(result)
        teams,announced=result
        self.assertEqual(len(teams["Melbourne Stars Men"]),11)
        self.assertEqual(len(teams["Brisbane Heat Men"]),11)
        self.assertEqual(announced,"2026-12-20T08:15:00+00:00")

    def test_full_published_squads_are_never_promoted_to_xi(self):
        payload=self.payload()
        payload["fixture"]["homeTeam"]["playingXI"]=[{"name":f"Player {i}"} for i in range(1,15)]
        self.assertIsNone(collect_official_xi(payload,["Melbourne Stars Men","Brisbane Heat Men"]))

    def test_no_announcement_timestamp_or_toss_means_no_xi(self):
        payload=self.payload()
        payload["fixture"].pop("xiAnnouncedAt")
        self.assertIsNone(collect_official_xi(payload,["Melbourne Stars Men","Brisbane Heat Men"]))
        payload=self.payload()
        payload["fixture"].pop("tossResult")
        payload["fixture"].pop("tossDecision")
        self.assertIsNone(collect_official_xi(payload,["Melbourne Stars Men","Brisbane Heat Men"]))

    def test_mens_target_cannot_accept_womens_team_list(self):
        payload=self.payload()
        payload["fixture"]["awayTeam"]["name"]="Brisbane Heat Women"
        self.assertIsNone(collect_official_xi(payload,["Melbourne Stars Men","Brisbane Heat Men"]))

    def test_source_is_first_party(self):
        self.assertTrue(valid_source_url("https://www.cricket.com.au/matches/CA:40726"))
        self.assertFalse(valid_source_url("https://www.cricbuzz.com/cricket-match-facts/12345/"))

if __name__=="__main__":
    unittest.main()
