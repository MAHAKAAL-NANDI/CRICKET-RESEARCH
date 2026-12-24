import unittest

from scripts.poll_sportmonks_dismissals import fixture_matches, resolve_fixture, build_snapshot


class SportmonksDismissalAdapterTests(unittest.TestCase):
    def setUp(self):
        self.target = {
            "date": "2026-12-24",
            "time": "19:00 IST",
            "venue": "Barabati Stadium, Cuttack, India",
            "team_1": "India",
            "team_2": "Sri Lanka",
        }
        self.research = {
            "target_match": self.target,
            "teams": [
                {"name": "India", "players": [{"name": f"India Player {i}"} for i in range(1, 12)]},
                {"name": "Sri Lanka", "players": [{"name": f"Sri Lanka Player {i}"} for i in range(1, 12)]},
            ],
        }
        self.fixture = {
            "id": 88771,
            "starting_at": "2026-12-24T13:30:00Z",
            "live": True,
            "localteam_id": 10,
            "visitorteam_id": 20,
            "localteam": {"id": 10, "name": "India"},
            "visitorteam": {"id": 20, "name": "Sri Lanka"},
            "venue": {"name": "Barabati Stadium"},
            "lineup": [
                {"id": i, "fullname": f"India Player {i}", "team_id": 10}
                for i in range(1, 12)
            ] + [
                {"id": i + 100, "fullname": f"Sri Lanka Player {i}", "team_id": 20}
                for i in range(1, 12)
            ],
            "balls": [
                {"batsman_id": 2, "score": {"is_wicket": True}},
                {"batsman_id": 3, "score": {"is_wicket": False}},
            ],
        }

    def test_exact_fixture_matches_by_teams_local_date_and_ground(self):
        self.assertTrue(fixture_matches(self.fixture, self.target))
        self.assertEqual(resolve_fixture([self.fixture], self.target), "88771")

    def test_rejects_wrong_date(self):
        fixture = dict(self.fixture, starting_at="2026-12-25T13:30:00Z")
        self.assertFalse(fixture_matches(fixture, self.target))

    def test_rejects_wrong_ground(self):
        fixture = dict(self.fixture, venue={"name": "Eden Gardens"})
        self.assertFalse(fixture_matches(fixture, self.target))

    def test_rejects_non_live_fixture(self):
        fixture = dict(self.fixture, live=False)
        self.assertFalse(fixture_matches(fixture, self.target))

    def test_maps_only_explicit_wicket_to_registered_player(self):
        result = build_snapshot(self.fixture, self.research)
        out_names = [p["name"] for p in result["teams"][0]["players"] if p["status"] == "out"]
        self.assertEqual(out_names, ["India Player 2"])
        self.assertEqual(result["teams"][1]["players"][0]["status"], "not_out")

    def test_rejects_unverified_or_incomplete_lineup(self):
        fixture = dict(self.fixture, lineup=self.fixture["lineup"][:-1])
        with self.assertRaisesRegex(RuntimeError, "lineup does not exactly"):
            build_snapshot(fixture, self.research)

    def test_rejects_wicket_for_unknown_batter_id(self):
        fixture = dict(self.fixture, balls=[{"batsman_id": 999, "score": {"is_wicket": True}}])
        with self.assertRaisesRegex(RuntimeError, "no batter mapped"):
            build_snapshot(fixture, self.research)


if __name__ == "__main__":
    unittest.main()
