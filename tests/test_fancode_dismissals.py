import unittest

from scripts.poll_fancode_dismissals import validate_snapshot


class FanCodeDismissalAdapterTests(unittest.TestCase):
    def setUp(self):
        self.research = {
            "target_match": {
                "fancode_match_id": "fc-123",
                "date": "2026-12-24",
                "venue": "Barabati Stadium, Cuttack, India",
                "team_1": "India",
                "team_2": "Sri Lanka",
            },
            "teams": [
                {"name": "India", "players": [{"name": f"India Player {i}"} for i in range(1, 12)]},
                {"name": "Sri Lanka", "players": [{"name": f"Sri Lanka Player {i}"} for i in range(1, 12)]},
            ],
        }
        self.payload = {
            "match_id": "fc-123",
            "date": "2026-12-24",
            "venue": "Barabati Stadium, Cuttack, India",
            "status": "LIVE",
            "teams": [
                {"name": "India", "players": [
                    {"name": f"India Player {i}", "status": "out" if i == 2 else "not_out"}
                    for i in range(1, 12)
                ]},
                {"name": "Sri Lanka", "players": [
                    {"name": f"Sri Lanka Player {i}", "status": "not_out"}
                    for i in range(1, 12)
                ]},
            ],
        }

    def test_accepts_verified_live_exact_fixture_snapshot(self):
        result = validate_snapshot(self.payload, self.research)
        self.assertEqual(result["match_status"], "live")
        self.assertEqual(result["source"], "FanCode authorized feed; fixture fc-123")
        self.assertEqual(
            [p["name"] for p in result["teams"][0]["players"] if p["status"] == "out"],
            ["India Player 2"],
        )

    def test_accepts_fixture_specific_feed_when_provider_id_is_not_preconfigured(self):
        research = dict(self.research)
        research["target_match"] = dict(self.research["target_match"])
        research["target_match"].pop("fancode_match_id")
        result = validate_snapshot(self.payload, research)
        self.assertEqual(result["match_status"], "live")

    def test_rejects_fixture_id_mismatch(self):
        payload = dict(self.payload, match_id="fc-other")
        with self.assertRaisesRegex(RuntimeError, "fixture ID"):
            validate_snapshot(payload, self.research)

    def test_rejects_date_mismatch(self):
        payload = dict(self.payload, date="2026-12-25")
        with self.assertRaisesRegex(RuntimeError, "date"):
            validate_snapshot(payload, self.research)

    def test_rejects_venue_mismatch(self):
        payload = dict(self.payload, venue="Different ground")
        with self.assertRaisesRegex(RuntimeError, "venue"):
            validate_snapshot(payload, self.research)

    def test_rejects_non_live_state(self):
        payload = dict(self.payload, status="UPCOMING")
        with self.assertRaisesRegex(RuntimeError, "live state"):
            validate_snapshot(payload, self.research)

    def test_rejects_partial_player_snapshot(self):
        payload = dict(self.payload)
        payload["teams"] = list(self.payload["teams"])
        payload["teams"][0] = dict(payload["teams"][0], players=self.payload["teams"][0]["players"][:-1])
        with self.assertRaisesRegex(RuntimeError, "exactly 11"):
            validate_snapshot(payload, self.research)

    def test_rejects_unknown_player(self):
        payload = dict(self.payload)
        payload["teams"] = list(self.payload["teams"])
        payload["teams"][0] = dict(payload["teams"][0], players=[
            dict(row, name="Unknown Player") if row["name"] == "India Player 1" else row
            for row in self.payload["teams"][0]["players"]
        ])
        with self.assertRaisesRegex(RuntimeError, "registered XI"):
            validate_snapshot(payload, self.research)


if __name__ == "__main__":
    unittest.main()
