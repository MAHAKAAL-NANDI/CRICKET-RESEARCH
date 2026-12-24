import unittest
from unittest.mock import patch
from scripts.bcci_scorecard_xi import parse_scorecard_xi, discover_official_xi, _scorecard_gid


def fixture_payload(date="2026-12-24", count=11):
    teams = [{"id":"6","name":"India"},{"id":"8","name":"Sri Lanka"}]
    innings = []
    for team_id, prefix in (("6","India Player"),("8","Sri Lanka Player")):
        rows = [{"playerId":str(i),"playerName":f"{prefix} {i}"} for i in range(1,count+1)]
        innings.append({
            "teamId":team_id,
            "battingRows":rows[:8],
            "didNotBat":rows[8:],
        })
    return {"data":{
        "generatedAt":"2026-12-24T16:54:45.000Z",
        "matchCentreHeader":{
            "gid":"0a730b9a-7b9e-4b07-a4d8-8a1986606856",
            "title":"India v Sri Lanka at Cuttack, 2nd T20I, 24 Dec 2026",
            "startDateTimeUtc":date+"T13:30:00Z",
            "teams":teams,
        },
        "innings":innings,
    }}


class BCCIScorecardXITests(unittest.TestCase):
    def setUp(self):
        self.match={"team_1":"India","team_2":"Sri Lanka","date":"2026-12-24",
                    "bcci_match_url":"https://www.bcci.tv/matches/0a730b9a-7b9e-4b07-a4d8-8a1986606856/More"}
    def test_numeric_bcci_route_resolves_canonical_uuid_from_page_metadata(self):
        canonical = "https://www.bcci.tv/matches/0a730b9a-7b9e-4b07-a4d8-8a1986606856/More"
        html = b'<html><head><link rel="canonical" href="' + canonical.encode() + b'"></head></html>'
        class Response:
            status = 200
            def geturl(self):
                return "https://www.bcci.tv/matches/237266/More"
            def read(self):
                return html
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
        with patch("scripts.bcci_scorecard_xi.urllib.request.urlopen", return_value=Response()):
            gid = _scorecard_gid("https://www.bcci.tv/matches/237266/More", lambda url: (fixture_payload(), url))
        self.assertEqual(gid, "0a730b9a-7b9e-4b07-a4d8-8a1986606856")

    def test_scorecard_combines_batting_and_did_not_bat_to_exact_eleven(self):
        result=parse_scorecard_xi(fixture_payload(),self.match)
        self.assertIsNotNone(result)
        self.assertEqual(len(result["teams"]["India"]),11)
        self.assertEqual(len(result["teams"]["Sri Lanka"]),11)
        self.assertEqual(result["source_type"],"official_live_scorecard")
        self.assertEqual(result["announced_at"],None)
    def test_rejects_wrong_fixture_date(self):
        self.assertIsNone(parse_scorecard_xi(fixture_payload("2026-12-25"),self.match))

    def test_fixture_date_uses_configured_local_timezone_not_utc_calendar_date(self):
        match = dict(self.match, date="2026-12-25", time="01:30 IST")
        payload = fixture_payload(date="2026-12-24")
        payload["data"]["matchCentreHeader"]["startDateTimeUtc"] = "2026-12-24T20:00:00Z"
        result = parse_scorecard_xi(payload, match)
        self.assertIsNotNone(result)
        self.assertEqual(result["target_match_key"], "India|Sri Lanka|2026-12-25")

    def test_rejects_naive_scorecard_start_timestamp(self):
        payload = fixture_payload()
        payload["data"]["matchCentreHeader"]["startDateTimeUtc"] = "2026-12-24T13:30:00"
        self.assertIsNone(parse_scorecard_xi(payload, self.match))
    def test_rejects_ten_players_per_side(self):
        self.assertIsNone(parse_scorecard_xi(fixture_payload(count=10),self.match))
    def test_rejects_duplicate_player_names_with_different_ids(self):
        payload=fixture_payload()
        payload["data"]["innings"][0]["didNotBat"][0]["playerName"]="India Player 1"
        self.assertIsNone(parse_scorecard_xi(payload,self.match))
    def test_discovery_matches_official_scorecard_names_to_published_squads(self):
        payload=fixture_payload()
        data={"teams":[{"name":team,"players":[{"name":f"{team} Player {i}"} for i in range(1,12)]}
                       for team in ("India","Sri Lanka")]}
        def mocked_fetch(url):
            return payload, url
        result=discover_official_xi(self.match,data,fetcher=mocked_fetch)
        self.assertIsNotNone(result)
        self.assertEqual(len(result["teams"]["India"]),11)
        self.assertEqual(len(result["teams"]["Sri Lanka"]),11)


if __name__ == "__main__":
    unittest.main()
