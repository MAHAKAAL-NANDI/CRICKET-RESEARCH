import unittest
from unittest.mock import patch
from scripts.cricket_australia_xi import extract_official_xi, discover_official_xi


class CricketAustraliaOfficialXITests(unittest.TestCase):
    def setUp(self):
        self.target = {
            "team_1": "Melbourne Renegades",
            "team_2": "Hobart Hurricanes",
            "date": "2026-12-24",
            "format": "T20",
            "competition": "Big Bash League 2026-27 — 11th Match",
        }
        self.fixture = {
            "id": 40728,
            "startDateTime": "2026-12-24T08:15:00Z",
            "tossResult": "Melbourne Renegades won the toss and elected to field.",
            "homeTeam": {"id": 105, "name": "Melbourne Renegades Men"},
            "awayTeam": {"id": 110, "name": "Hobart Hurricanes Men"},
        }
        self.players = []
        for team_id, prefix in ((105, "Renegade"), (110, "Hurricane")):
            for index in range(11):
                self.players.append({
                    "id": team_id * 100 + index,
                    "teamId": team_id,
                    "displayName": prefix + " Player " + str(index + 1),
                    "isTwelthMan": False,
                })
        self.card = {"fixture": self.fixture, "players": self.players}

    def test_accepts_exact_fixture_with_eleven_per_team(self):
        result = extract_official_xi(
            self.card, self.target,
            "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728",
            "2026-12-24T09:00:00+00:00",
        )
        self.assertIsNotNone(result)
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(result["source_type"], "official_live_scorecard")
        self.assertEqual(len(result["teams"]["Melbourne Renegades"]), 11)
        self.assertEqual(len(result["teams"]["Hobart Hurricanes"]), 11)
        self.assertIsNone(result["announced_at"])
        self.assertEqual(result["observed_at"], "2026-12-24T09:00:00+00:00")

    def test_rejects_wrong_date_or_fixture(self):
        card = {"fixture": dict(self.fixture, startDateTime="2026-12-25T08:15:00Z"), "players": self.players}
        self.assertIsNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728"))
        card = {"fixture": dict(self.fixture, id=99999), "players": self.players}
        self.assertIsNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=99999", expected_fixture_id=40728))

    def test_rejects_missing_player_and_keeps_twelfth_man_out(self):
        card = {"fixture": self.fixture, "players": self.players[:-1]}
        self.assertIsNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728"))
        card = {"fixture": self.fixture, "players": self.players + [{
            "id": 999999, "teamId": 105, "displayName": "Twelfth Man", "isTwelthMan": True
        }]}
        self.assertIsNotNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728"))


    @patch("scripts.cricket_australia_xi.get_json")
    def test_discovers_exact_fixture_from_official_fixture_feed(self, mocked_get):
        feed = {"fixtures": [{
            "id": 40728,
            "startDateTime": "2026-12-24T08:15:00Z",
            "gameType": "T20 Domestic",
            "isWomensMatch": False,
            "tour": {"name": "KFC Big Bash League"},
        }]}
        scorecard = {"fixture": self.fixture, "players": self.players}
        mocked_get.side_effect = [
            (feed, "https://apiv2.cricket.com.au/web/fixtures?year=2026"),
            (scorecard, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728"),
        ]
        result = discover_official_xi(self.target)
        self.assertIsNotNone(result)
        self.assertEqual(result["target_match_key"], "Melbourne Renegades|Hobart Hurricanes|2026-12-24")
        self.assertIn("fixtureId=40728", result["source"])
        self.assertEqual(mocked_get.call_count, 2)

    @patch("scripts.cricket_australia_xi.get_json")
    def test_prefers_fixture_id_from_official_ca_url_and_survives_feed_failure(self, mocked_get):
        target = dict(self.target, sources=["https://www.cricket.com.au/matches/CA:40731"])
        scorecard = {"fixture": dict(self.fixture, id=40731), "players": self.players}
        mocked_get.side_effect = [
            RuntimeError("fixture feed unavailable"),
            (scorecard, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40731"),
        ]
        result = discover_official_xi(target)
        self.assertIsNotNone(result)
        self.assertIn("fixtureId=40731", result["source"])
        self.assertEqual(mocked_get.call_count, 2)
        self.assertEqual(mocked_get.call_args_list[0].args[0], "/fixtures")
        self.assertEqual(mocked_get.call_args_list[1].args[1]["fixtureId"], "40731")

    def test_extracts_fixture_id_from_percent_encoded_ca_match_url(self):
        from scripts.cricket_australia_xi import _direct_fixture_ids
        target = dict(self.target, sources=[
            "https://www.cricket.com.au/matches/CA%3A40735/perth-scorchers-men-sydney-thunder-men-match-17",
            "https://web.cricket-australia.pulselive.com/matches/CA%3A40735/perth-scorchers-men-sydney-thunder-men-match-17",
        ])
        self.assertEqual(_direct_fixture_ids(target), ["40735"])

    def test_ignores_untrusted_urls_when_extracting_direct_fixture_ids(self):
        from scripts.cricket_australia_xi import _direct_fixture_ids
        target = dict(self.target, sources=[
            "https://www.cricbuzz.com/matches/CA:99999",
            "http://www.cricket.com.au/matches/CA:88888",
            "https://www.cricket.com.au/matches/CA:40731",
        ])
        self.assertEqual(_direct_fixture_ids(target), ["40731"])

    def test_excludes_designated_fielders_from_the_playing_xi(self):
        # Cricket Australia lists the designated fielder separately from the
        # eleven players who take part in the match.
        players = list(self.players)
        players.extend([
            {
                "id": 999001, "teamId": 105,
                "displayName": "Renegades Designated Fielder",
                "isTwelthMan": False, "isDesignatedFielder": True,
            },
            {
                "id": 999002, "teamId": 110,
                "displayName": "Hurricanes Designated Fielder",
                "isTwelthMan": False, "isDesignatedFielder": True,
            },
        ])
        result = extract_official_xi(
            {"fixture": self.fixture, "players": players},
            self.target,
            "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728",
            "2026-12-24T09:00:00+00:00",
        )
        self.assertIsNotNone(result)
        self.assertEqual(len(result["teams"]["Melbourne Renegades"]), 11)
        self.assertEqual(len(result["teams"]["Hobart Hurricanes"]), 11)
        self.assertNotIn("Renegades Designated Fielder", result["teams"]["Melbourne Renegades"])
        self.assertNotIn("Hurricanes Designated Fielder", result["teams"]["Hobart Hurricanes"])

    def test_rejects_wrong_teams(self):
        card = {"fixture": dict(self.fixture, awayTeam={"id": 110, "name": "Sydney Sixers"}), "players": self.players}
        self.assertIsNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728"))


if __name__ == "__main__":
    unittest.main()
