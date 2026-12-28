import importlib.util
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "fetch_opencricket_profiles",
    Path(__file__).resolve().parents[1] / "scripts" / "fetch_opencricket_profiles.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FakeResponse:
    status = 200
    headers = {"Content-Type": "application/json"}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps({"data": [{"id": "player_cs_123", "name": "Test Player"}]}).encode()


class OpenCricketProfileTests(unittest.TestCase):
    def test_api_uses_documented_bearer_authorization(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            return FakeResponse()

        with patch.object(MODULE.urllib.request, "urlopen", side_effect=fake_urlopen):
            payload, headers, url = MODULE.api_get("/search", "secret-key", {"q": "Test Player", "type": "player", "limit": 10})

        request = captured["request"]
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-key")
        self.assertIsNone(request.get_header("X-api-key"))
        self.assertIn("/v1/search?", url)
        self.assertEqual(payload["data"][0]["name"], "Test Player")
        self.assertEqual(captured["timeout"], 25)

    def test_exact_player_match_uses_stable_id(self):
        rows = [
            {"type": "player", "name": "Test Player", "id": "player_cs_123"},
            {"type": "player", "name": "Test Player Jr", "id": "player_cs_456"},
        ]
        self.assertEqual(MODULE.exact_player_id(rows, "Test Player"), "player_cs_123")

    def test_ambiguous_exact_matches_are_rejected(self):
        rows = [
            {"type": "player", "name": "Test Player", "id": "player_cs_123"},
            {"type": "player", "name": "Test Player", "id": "player_cs_456"},
        ]
        self.assertIsNone(MODULE.exact_player_id(rows, "Test Player"))

    def test_search_rows_accepts_wrapped_results(self):
        payload = {"data": {"results": [{"type": "player", "name": "Test Player", "id": "player_cs_123"}]}}
        self.assertEqual(MODULE.search_rows(payload)[0]["id"], "player_cs_123")

    def test_search_rows_rejects_unexpected_shapes(self):
        self.assertEqual(MODULE.search_rows({"data": {"unexpected": []}}), [])

    def test_profile_requests_are_capped_per_fixture_across_workflows(self):
        india = [f"India Player {i}" for i in range(1, 12)]
        sri_lanka = [f"Sri Lanka Player {i}" for i in range(1, 12)]
        target = {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-24",
                  "icc_match_url": "https://www.icc-cricket.com/matches/270285/india-vs-sri-lanka"}
        data = {
            "target_match": target,
            "teams": [
                {"name": "India", "players": [{"name": name} for name in india]},
                {"name": "Sri Lanka", "players": [{"name": name} for name in sri_lanka]},
            ],
            "official_playing_xi": {
                "status": "confirmed",
                "target_match_key": "India|Sri Lanka|2026-12-24",
                "source": target["icc_match_url"],
                "source_type": "official_live_scorecard",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "teams": {"India": india, "Sri Lanka": sri_lanka},
            },
            "opencricket_profile_batch": {
                "target_match_key": "India|Sri Lanka|2026-12-24",
                "player_names": ["India Player 1", "Sri Lanka Player 1", "India Player 2",
                                 "Sri Lanka Player 2", "India Player 3"],
                "requested_players": 5,
                "request_count": 10,
            },
        }
        calls = []
        def forbidden_request(*args, **kwargs):
            calls.append((args, kwargs))
            raise AssertionError("The fixture profile allowance is already exhausted")
        updated, errors = MODULE.collect(data, "secret-key", get=forbidden_request)
        self.assertEqual(updated, 0)
        self.assertTrue(any("five-player" in error for error in errors))
        self.assertEqual(calls, [])
        self.assertEqual(data["opencricket_profile_status"], "fixture_quota_capped")

    def test_profile_collection_includes_published_squad_before_official_xi(self):
        data = {
            "target_match": {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-24"},
            "teams": [{"name": "India", "players": [{"name": "Test Player"}]}],
        }
        calls = []

        def empty_search(path, key, params):
            calls.append((path, params))
            return {"data": []}, {}, "https://api.opencricket.example/v1/search"

        updated, errors = MODULE.collect(data, "secret-key", get=empty_search)
        self.assertEqual(updated, 0)
        self.assertTrue(errors)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1]["q"], "Test Player")
        self.assertNotEqual(data.get("opencricket_profile_status"), "deferred_until_official_xi")


if __name__ == "__main__":
    unittest.main()
