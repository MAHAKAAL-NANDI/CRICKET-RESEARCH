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

    def test_api_get_retries_transient_429_and_honors_retry_after(self):
        calls = []
        class RateLimitResponse:
            headers = {"Retry-After": "12"}
        def fake_get(path, key, params=None):
            calls.append(path)
            if len(calls) == 1:
                raise MODULE.urllib.error.HTTPError(
                    "https://opencricketapi.com/v1/search", 429, "Too Many Requests",
                    RateLimitResponse.headers, None,
                )
            return {"data": []}, {}, "https://opencricketapi.com/v1/search"
        with patch.object(MODULE.time, "sleep") as sleeper, patch.object(MODULE.time, "monotonic", side_effect=[0.0, 0.0, 12.0]):
            data = {"target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
                    "teams": [{"name": "A", "players": [{"name": "Player A"}]}]}
            updated, errors = MODULE.collect(data, "key", max_players=1, get=fake_get)
        self.assertEqual(updated, 0)
        self.assertTrue(errors)
        self.assertEqual(calls, ["/search", "/search"])
        self.assertTrue(any(call.args == (12.0,) for call in sleeper.call_args_list))

    def test_opencricket_429_does_not_mark_unprocessed_player_as_completed(self):
        calls = []
        def always_rate_limited(path, key, params=None):
            calls.append(path)
            raise MODULE.urllib.error.HTTPError(
                "https://opencricketapi.com/v1/search", 429, "Too Many Requests",
                {"Retry-After": "6.1"}, None,
            )
        data = {"target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
                "teams": [{"name": "A", "players": [{"name": "Player A"}]}]}
        with patch.object(MODULE.time, "sleep"), patch.object(MODULE.time, "monotonic", return_value=10.0):
            _, errors = MODULE.collect(data, "key", max_players=1, get=always_rate_limited)
            self.assertEqual(len(calls), 3)
            self.assertTrue(errors)
            self.assertEqual(data["opencricket_profile_batch"]["player_names"], [])
            self.assertEqual(data["teams"][0]["players"][0]["opencricket_history_recovery"]["status"], "RETRY_REQUIRED")
            # A later workflow run must select the same player again, not treat
            # a preselected-but-never-processed name as already attempted.
            _, _ = MODULE.collect(data, "key", max_players=1, get=always_rate_limited)
        self.assertEqual(len(calls), 6)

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
                "version": 2,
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
        updated, errors = MODULE.collect(data, "secret-key", max_players=5, get=forbidden_request)
        self.assertEqual(updated, 0)
        self.assertTrue(any("configured OpenCricket profile allowance" in error for error in errors))
        self.assertEqual(calls, [])
        self.assertEqual(data["opencricket_profile_status"], "fixture_quota_capped")

    def test_legacy_batch_does_not_skip_players_marked_before_requests_completed(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{"name": "Player A"}]}],
            "opencricket_profile_batch": {
                "target_match_key": "A|B|2026-12-30",
                "player_names": ["Player A", "Player B"],
                "requested_players": 2,
            },
        }
        calls = []
        def retryable_429(path, key, params=None):
            calls.append(path)
            raise MODULE.urllib.error.HTTPError(
                "https://opencricketapi.com/v1/search", 429, "Too Many Requests",
                {"Retry-After": "6.1"}, None,
            )
        with patch.object(MODULE.time, "sleep"), patch.object(MODULE.time, "monotonic", return_value=10.0):
            MODULE.collect(data, "secret-key", max_players=1, get=retryable_429)
        self.assertEqual(calls, ["/search", "/search", "/search"])
        self.assertEqual(data["opencricket_profile_batch"]["version"], 2)
        self.assertEqual(data["opencricket_profile_batch"]["player_names"], [])

    def test_profile_collection_can_cover_every_player_in_both_published_squads(self):
        perth = [f"Perth Player {i}" for i in range(1, 13)]
        thunder = [f"Thunder Player {i}" for i in range(1, 13)]
        data = {
            "target_match": {"team_1": "Perth Scorchers", "team_2": "Sydney Thunder", "date": "2026-12-30"},
            "teams": [
                {"name": "Perth Scorchers", "players": [{"name": name} for name in perth]},
                {"name": "Sydney Thunder", "players": [{"name": name} for name in thunder]},
            ],
        }
        calls = []
        def fake_get(path, key, params=None):
            calls.append((path, params))
            if path == "/search":
                name = params["q"]
                return {"data": [{"type": "player", "name": name, "id": "id-" + name.replace(" ", "-")}]}, {}, "https://opencricketapi.com/v1/search"
            name = path.rsplit("/", 1)[-1].replace("id-", "").replace("-", " ")
            return {"data": {"name": name, "career": {}, "recent_matches": []}, "meta": {}}, {}, "https://opencricketapi.com/v1" + path

        with patch.object(MODULE.time, "sleep", return_value=None):
            updated, errors = MODULE.collect(data, "secret-key", max_players=40, get=fake_get)

        self.assertEqual(updated, 24)
        self.assertEqual(errors, [])
        self.assertEqual(len(calls), 48)
        self.assertTrue(all(player.get("opencricket_profile") for team in data["teams"] for player in team["players"]))
        self.assertEqual(data["opencricket_profile_batch"]["requested_players"], 24)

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
