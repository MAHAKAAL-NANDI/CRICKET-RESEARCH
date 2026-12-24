import unittest
from datetime import datetime, timezone

from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_opencricket_research as research


def match_row(mid, day, team_a, team_b, team_a_id, team_b_id, venue_id, venue_name, winner_id):
    return {
        "id": mid,
        "date": day,
        "format": "T20I",
        "gender": "male",
        "teams": [
            {"id": team_a_id, "name": team_a},
            {"id": team_b_id, "name": team_b},
        ],
        "venue": {"id": venue_id, "name": venue_name, "city": "Cuttack"},
        "innings": [
            {"number": 1, "team_id": team_a_id, "team": team_a,
             "total": {"runs": 160, "wickets": 6, "overs": "20"}},
            {"number": 2, "team_id": team_b_id, "team": team_b,
             "total": {"runs": 155, "wickets": 8, "overs": "20"}},
        ],
        "winner_id": winner_id,
        "result": team_a + " won by 5 runs" if winner_id == team_a_id else team_b + " won by 2 wickets",
        "source": {"name": "Cricsheet", "url": "https://cricsheet.org/matches/" + mid},
    }


class OpenCricketSharedResearchTests(unittest.TestCase):
    def test_exact_entity_resolution_rejects_ambiguous_results(self):
        rows = [
            {"type": "team", "id": "team1", "name": "India"},
            {"type": "team", "id": "team2", "name": "India"},
        ]
        self.assertIsNone(research.exact_entity_id(rows, "India", "team"))

    def test_venue_resolution_uses_exact_city_when_api_name_has_city_suffix(self):
        rows = [{"type": "venue", "id": "venue1", "name": "Barabati Stadium, Cuttack", "city": "Cuttack"}]
        self.assertEqual(research.exact_entity_id(rows, "Barabati Stadium", "venue", "Cuttack"), "venue1")

    def test_fresh_complete_panels_skip_duplicate_api_requests(self):
        row = {"date": "2026-12-20", "teams": "India vs Sri Lanka", "score": "160/6 (20) vs 155/8 (20)",
               "result": "India won by 5 runs", "source": "https://cricsheet.org/matches/example"}
        form1 = {"date": "2026-12-20", "opponent": "Sri Lanka", "score": "160/6 (20)",
                 "opponent_score": "155/8 (20)", "result": "Won", "source": row["source"]}
        form2 = {"date": "2026-12-20", "opponent": "India", "score": "155/8 (20)",
                 "opponent_score": "160/6 (20)", "result": "Lost", "source": row["source"]}
        data = {
            "target_match": {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-24",
                             "venue": "Barabati Stadium, Cuttack, India"},
            "h2h_last_5": [dict(row) for _ in range(5)],
            "team_last_5": {"India": [dict(form1) for _ in range(5)], "Sri Lanka": [dict(form2) for _ in range(5)]},
            "venue_last_10_matches": [dict(row) for _ in range(10)],
            "same_ground_last_5": {"verified": True, "matches": [dict(row) for _ in range(5)]},
            "opencricket_shared_research": {
                "target_match_key": "India|Sri Lanka|2026-12-24", "status": "success",
                "checked_at": datetime.now(timezone.utc).isoformat(),
            },
        }
        calls = []
        requests, errors = research.main_collect(
            data, "test-key", get=lambda *args, **kwargs: calls.append((args, kwargs)),
            sleep=lambda _: None,
        )
        self.assertEqual(requests, 0)
        self.assertEqual(calls, [])
        self.assertTrue(any("Skipped" in error for error in errors))

    def test_starter_api_populates_all_shared_match_panels(self):
        team1_id, team2_id, venue_id = "team_cs_india", "team_cs_sri-lanka", "venue_cs_barabati"
        india_rows = [
            match_row(f"india-{i}", f"2026-12-{20-i:02d}", "India", "Sri Lanka",
                      team1_id, team2_id, venue_id, "Barabati Stadium", team1_id)
            for i in range(5)
        ]
        sri_lanka_rows = list(india_rows)
        venue_rows = list(india_rows)
        for i in range(5):
            venue_rows.append(
                match_row(f"other-{i}", f"2026-12-{10-i:02d}", f"Other {i}", f"Guest {i}",
                          f"other-{i}", f"guest-{i}", venue_id, "Barabati Stadium", f"other-{i}")
            )
        calls = []

        def fake_get(path, key, params=None):
            calls.append((path, params or {}))
            if path == "/search":
                query = (params or {}).get("q")
                if query == "India":
                    return {"data": [{"type": "team", "id": team1_id, "name": "India"}]}, {}, "search-india"
                if query == "Sri Lanka":
                    return {"data": [{"type": "team", "id": team2_id, "name": "Sri Lanka"}]}, {}, "search-sri-lanka"
                return {"data": [{"type": "venue", "id": venue_id, "name": "Barabati Stadium", "city": "Cuttack"}]}, {}, "search-venue"
            if path == "/matches":
                params = params or {}
                if params.get("team") == team1_id:
                    return {"data": india_rows}, {}, "matches-india"
                if params.get("team") == team2_id:
                    return {"data": sri_lanka_rows}, {}, "matches-sri-lanka"
                if params.get("venue") == venue_id:
                    return {"data": venue_rows}, {}, "matches-venue"
            raise AssertionError(f"Unexpected OpenCricket request: {path} {params}")

        data = {
            "target_match": {
                "team_1": "India", "team_2": "Sri Lanka",
                "date": "2026-12-24", "venue": "Barabati Stadium, Cuttack, India",
                "competition": "Sri Lanka in India 2026/27",
            },
            "teams": [],
        }
        requests, errors = research.main_collect(data, "test-key", get=fake_get, sleep=lambda _: None)
        self.assertEqual(errors, [])
        self.assertEqual(requests, 6)
        self.assertEqual(len(calls), 6)
        self.assertEqual(len(data["team_last_5"]["India"]), 5)
        self.assertEqual(len(data["team_last_5"]["Sri Lanka"]), 5)
        self.assertEqual(len(data["h2h_last_5"]), 5)
        self.assertEqual(len(data["venue_last_10_matches"]), 10)
        self.assertTrue(data["same_ground_last_5"]["verified"])
        self.assertEqual(len(data["same_ground_last_5"]["matches"]), 5)
        self.assertTrue(all(row["source"].startswith("https://") for row in data["h2h_last_5"]))
        self.assertTrue(all(" vs " in row["score"] for row in data["venue_last_10_matches"]))


if __name__ == "__main__":
    unittest.main()
