import unittest
from scripts.cricket_australia_xi import extract_official_xi


class CricketAustraliaOfficialXITests(unittest.TestCase):
    def setUp(self):
        self.target = {
            "team_1": "Melbourne Renegades",
            "team_2": "Hobart Hurricanes",
            "date": "2026-12-24",
            "format": "T20",
        }
        self.fixture = {
            "id": 40728,
            "startDateTime": "2026-12-24T08:15:00Z",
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
        self.assertIsNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=99999"))

    def test_rejects_missing_player_and_keeps_twelfth_man_out(self):
        card = {"fixture": self.fixture, "players": self.players[:-1]}
        self.assertIsNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728"))
        card = {"fixture": self.fixture, "players": self.players + [{
            "id": 999999, "teamId": 105, "displayName": "Twelfth Man", "isTwelthMan": True
        }]}
        self.assertIsNotNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728"))

    def test_rejects_wrong_teams(self):
        card = {"fixture": dict(self.fixture, awayTeam={"id": 110, "name": "Sydney Sixers"}), "players": self.players}
        self.assertIsNone(extract_official_xi(card, self.target, "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40728"))


if __name__ == "__main__":
    unittest.main()
