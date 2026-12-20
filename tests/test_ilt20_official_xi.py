import unittest

from scripts.poll_ilt20_playing_xi import collect_official_xi, payloads_from_html

class ILT20OfficialXITests(unittest.TestCase):
    def setUp(self):
        self.expected=["Abu Dhabi Knight Riders","Gulf Giants"]
        self.payload={
            "fixture":{
                "matchCentreId":"55507",
                "tossResult":"Abu Dhabi Knight Riders won the toss",
                "xiAnnouncedAt":"2026-12-20T12:45:00Z",
                "homeTeam":{"name":"Abu Dhabi Knight Riders","playingXI":[{"name":f"ADKR Player {i}"} for i in range(1,12)]},
                "awayTeam":{"name":"Gulf Giants","playingXI":[{"name":f"GG Player {i}"} for i in range(1,12)]}
            }
        }

    def test_requires_exact_fixture_toss_timestamp_and_two_exact_elevens(self):
        result=collect_official_xi(self.payload,"55507",self.expected)
        self.assertIsNotNone(result)
        teams,announced=result
        self.assertEqual(len(teams[self.expected[0]]),11)
        self.assertEqual(len(teams[self.expected[1]]),11)
        self.assertEqual(announced,"2026-12-20T12:45:00+00:00")

    def test_rejects_roster_list_longer_than_eleven(self):
        payload=self.payload.copy()
        payload["fixture"]=dict(self.payload["fixture"])
        payload["fixture"]["homeTeam"]=dict(self.payload["fixture"]["homeTeam"])
        payload["fixture"]["homeTeam"]["playingXI"]=[{"name":f"ADKR Player {i}"} for i in range(1,24)]
        self.assertIsNone(collect_official_xi(payload,"55507",self.expected))

    def test_rejects_missing_announcement_time(self):
        payload=self.payload.copy()
        payload["fixture"]=dict(self.payload["fixture"])
        payload["fixture"].pop("xiAnnouncedAt")
        self.assertIsNone(collect_official_xi(payload,"55507",self.expected))

    def test_rejects_wrong_match_centre_id(self):
        self.assertIsNone(collect_official_xi(self.payload,"55508",self.expected))

    def test_reads_json_payload_only_from_script_block(self):
        html='<script id="__INITIAL_STATE__" type="application/json">{"fixture":{"matchCentreId":"55507"}}</script>'
        payloads=payloads_from_html(html)
        self.assertEqual(payloads[0]["fixture"]["matchCentreId"],"55507")

if __name__=="__main__":
    unittest.main()
