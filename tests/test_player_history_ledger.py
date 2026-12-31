import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.update_player_history_ledger import refresh_player_history_ledger, validate_player_history_ledger


def make_records(count):
    return [
        {
            "date": f"2026-12-{index:02d}", "match_date": f"2026-12-{index:02d}",
            "opponent": f"Opponent {index}", "format": "T20", "gender": "male",
            "match_id": f"match-{index}",
            "source": f"https://scorecards.example/match-{index}",
            "source_url": f"https://scorecards.example/match-{index}",
            "source_name": "Example scorecard source",
            "fetched_at": "2026-12-29T00:00:00Z",
            "batting": {"runs": index}, "bowling": {"status": "did_not_bowl"},
        }
        for index in range(1, count + 1)
    ]


def _identity_source_evidence(urls, stable_id, dob, team, country, player_name="Example Player"):
    import hashlib, json
    day=__import__("datetime").date.fromisoformat(dob)
    official_body=json.dumps({"players":[{"id":stable_id,"displayName":player_name,"dob":dob}]})
    independent_body=(
        f"<html><h1>{player_name}</h1><img alt='{country}'>"
        f"<div>Born {day.strftime('%B %d, %Y')}</div>"
        f"<div>Teams {team}</div><h3>ICC RANKINGS</h3></html>"
    )
    official_url="https://apiv2.cricket.com.au/web/players?playerIds="+stable_id
    independent_url="https://www.cricbuzz.com/profiles/123/"+__import__("re").sub(r"[^a-z0-9]+","-",player_name.casefold()).strip("-")
    return [
        {"source_url":official_url,"source_player_id":stable_id,"retrieved_at":"2026-12-29T10:00:00Z",
         "response_body":official_body,"content_sha256":hashlib.sha256(official_body.encode()).hexdigest()},
        {"source_url":independent_url,"source_player_id":"123","retrieved_at":"2026-12-29T10:01:00Z",
         "response_body":independent_body,"content_sha256":hashlib.sha256(independent_body.encode()).hexdigest()},
    ]


class PlayerHistoryLedgerTests(unittest.TestCase):
    def test_cricsheet_records_get_canonical_source_name_before_ledger_validation(self):
        records = make_records(10)
        for row in records:
            row["source"] = "https://cricsheet.org/downloads/all_json.zip"
            row["source_url"] = row["source"]
            # A merged row may carry a conflicting source label from another provider.
            row["source_name"] = "Cricket Australia official scorecard"
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{
                "name": "Player A", "recent_matches": records,
                "history_status": "complete_last_10",
                "history_required_records": 10,
                "history_verified_records": 10,
                "history_checked_at": "2026-12-29T00:00:00Z",
                "history_sources_checked": ["Cricsheet T20 archive"],
            }]}],
        }
        refresh_player_history_ledger(data, "2026-12-29T00:00:00+00:00")
        player = data["teams"][0]["players"][0]
        self.assertEqual(player["history_recovery"]["status"], "COMPLETE")
        self.assertEqual(player["history_recovery"]["verified_records"], 10)
        self.assertTrue(all(
            row["source_name"] == "Cricsheet T20 archive"
            and row["source_url"] == "https://cricsheet.org/downloads/all_json.zip"
            for row in player["recent_matches"]
        ))
        self.assertTrue(data["player_history_ledger"]["complete"])

    def test_partial_player_is_persisted_as_retry_required_on_provider_throttle(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "google_player_history_failures": {"Player A": "Google returned no usable candidates"},
            "espncricinfo_direct_failures": {"Player A": "HTTP Error 429: Too Many Requests"},
            "teams": [{"name": "A", "players": [{
                "name": "Player A", "recent_matches": make_records(4),
                "history_status": "partial_verified_history",
                "history_required_records": 10,
                "history_sources_checked": ["Cricsheet"],
            }]}],
        }
        refresh_player_history_ledger(data, "2026-12-29T00:00:00+00:00")
        player = data["teams"][0]["players"][0]
        self.assertEqual(player["history_recovery"]["status"], "RETRY_REQUIRED")
        self.assertEqual(player["history_recovery"]["verified_records"], 4)
        self.assertEqual(player["history_recovery"]["next_action"], "retry_failed_provider_or_use_another_source")
        self.assertFalse(data["player_history_ledger"]["complete"])

    def test_complete_short_career_audit_overrides_provisional_partial_status(self):
        records = make_records(3)
        match_ids = [row["match_id"] for row in records]
        official_urls = [f"https://apiv2.cricket.com.au/web/views/scorecard?fixtureId={i}" for i in range(1, 4)]
        for row, url in zip(records, official_urls):
            row["source"] = url
            row["source_url"] = url
            row["source_name"] = "Cricket Australia official scorecard"
            row["sources"] = [url]
        evidence = [
            {
                "source_url": official_urls[0],
                "source_urls": official_urls,
                "content_sha256": "a" * 64,
                "retrieved_at": "2026-12-29T20:00:00Z",
                "player_name": "Player A",
                "career_t20_appearances": 3,
                "match_ids": match_ids,
                "finding": "All official scorecards for this player's retained T20-family career were audited.",
            },
            {
                "source_url": "https://advancecricket.com/player/player-a/123",
                "content_sha256": "b" * 64,
                "retrieved_at": "2026-12-29T20:01:00Z",
                "player_name": "Player A",
                "career_t20_appearances": 3,
                "match_ids": match_ids,
                "finding": "Independent profile reconciles the complete T20 career total.",
            },
        ]
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "google_player_history_failures": {"Player A": "No uniquely identity-verified ESPNcricinfo profile"},
            "teams": [{"name": "A", "players": [{
                "name": "Player A",
                "history_identity_corroboration": {
                    "stable_player_id": "test-player-a-123", "date_of_birth": "1998-01-01",
                    "team": "A", "country": "Example Country",
                    "source_evidence": _identity_source_evidence([], "test-player-a-123", "1998-01-01", "A", "Example Country", "Player A"),
                },
                "recent_matches": records,
                "history_status": "partial_verified_history",
                "history_required_records": 10,
                "history_checked_at": "2026-12-29T20:00:00Z",
                "history_sources_checked": ["Cricket Australia official scorecards", "ESPNcricinfo career profile"],
                "history_career_coverage": {
                    "career_t20_appearances": 3,
                    "verified_match_records": 3,
                    "coverage_complete": True,
                    "evidence": evidence,
                },
            }]}],
        }
        refresh_player_history_ledger(data, "2026-12-29T21:00:00Z")
        player = data["teams"][0]["players"][0]
        self.assertEqual(player["history_status"], "complete_career_under_10")
        self.assertEqual(player["history_recovery"]["status"], "AUDITED_SHORT_CAREER")
        self.assertEqual(player["history_recovery"]["verified_records"], 3)
        self.assertTrue(data["player_history_ledger"]["complete"])

    def test_ambiguous_identity_is_not_misclassified_as_a_transient_provider_failure(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "espncricinfo_direct_failures": {"Player A": "Google did not identify one unambiguous ESPN player profile"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": [],
                "history_status": "no_verified_records_in_checked_sources"}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "IDENTITY_UNVERIFIED")

    def test_ten_verified_records_are_complete_only_with_validated_history_status(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": make_records(10),
                "history_status": "complete_last_10", "history_required_records": 10}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "COMPLETE")
        self.assertTrue(data["player_history_ledger"]["complete"])

    def test_empty_squad_is_never_marked_complete(self):
        data = {"target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"}, "teams": []}
        refresh_player_history_ledger(data)
        self.assertFalse(data["player_history_ledger"]["complete"])
        self.assertEqual(data["player_history_ledger"]["published_squad_player_count"], 0)

    def test_ledger_validator_rejects_missing_ledger_and_wrong_fixture(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{"name": "Player A"}]},
                      {"name": "B", "players": [{"name": "Player B"}]}],
        }
        ok, reason = validate_player_history_ledger(data)
        self.assertFalse(ok)
        self.assertIn("different fixture or is missing", reason)

    def test_ledger_validator_requires_every_player_to_be_complete(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [
                {"name": "A", "players": [{"name": "Player A", "recent_matches": make_records(10),
                    "history_status": "complete_last_10", "history_recovery": {
                        "target_match_key": "A|B|2026-12-30", "status": "COMPLETE",
                        "verified_records": 10, "required_records": 10}}]},
                {"name": "B", "players": [{"name": "Player B", "recent_matches": make_records(4),
                    "history_status": "partial_verified_history", "history_recovery": {
                        "target_match_key": "A|B|2026-12-30", "status": "RETRY_REQUIRED",
                        "verified_records": 4, "required_records": 10}}]},
            ],
            "player_history_ledger": {
                "target_match_key": "A|B|2026-12-30", "published_squad_player_count": 2,
                "status_counts": {"COMPLETE": 1, "AUDITED_SHORT_CAREER": 0,
                    "INCOMPLETE": 0, "RETRY_REQUIRED": 1, "IDENTITY_UNVERIFIED": 0},
                "complete": False,
            },
        }
        ok, reason = validate_player_history_ledger(data)
        self.assertFalse(ok)
        self.assertIn("ledger is incomplete", reason)

    def test_ledger_purges_legacy_espn_profile_summary_rows(self):
        summary = {
            "date": "2026-12-20", "match_date": "2026-12-20",
            "opponent": "Summary Opponent", "format": "T20", "gender": "male",
            "match_id": "espn_scorecard:98765",
            "source": "https://www.espncricinfo.com/series/example/scorecard/98765/full-scorecard",
            "source_url": "https://www.espncricinfo.com/series/example/scorecard/98765/full-scorecard",
            "source_name": "ESPNcricinfo scorecard",
            "fetched_at": "2026-12-20T12:00:00Z",
            "batting": {"runs": 34}, "bowling": {"status": "did_not_bowl"},
        }
        player = {
            "name": "Player A", "recent_matches": make_records(10) + [summary],
            "history_status": "complete_last_10", "history_required_records": 10,
        }
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [player]}],
        }
        refresh_player_history_ledger(data, "2026-12-29T00:00:00Z")
        self.assertEqual(len(player["recent_matches"]), 10)
        self.assertFalse(any(
            "espncricinfo.com" in str(row.get("source_url") or row.get("source") or "")
            for row in player["recent_matches"]
        ))

    def test_legacy_espn_purge_downgrades_stale_complete_status_below_ten(self):
        summary = {
            "date": "2026-12-20", "match_date": "2026-12-20",
            "opponent": "Summary Opponent", "format": "T20", "gender": "male",
            "match_id": "espn_scorecard:98765",
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html",
            "source_url": "https://stats.espncricinfo.com/ci/engine/player/123.html",
            "source_name": "ESPNcricinfo scorecard",
            "fetched_at": "2026-12-20T12:00:00Z",
            "content_sha256": "a" * 64,
            "batting": {"runs": 34}, "bowling": {"status": "did_not_bowl"},
        }
        player = {
            "name": "Player A", "recent_matches": make_records(6) + [summary],
            "history_status": "complete_last_10", "history_verified_records": 10,
            "history_required_records": 10,
        }
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [player]}],
        }
        refresh_player_history_ledger(data, "2026-12-29T00:00:00Z")
        self.assertEqual(len(player["recent_matches"]), 6)
        self.assertEqual(player["history_verified_records"], 6)
        self.assertEqual(player["history_status"], "partial_verified_history")
        self.assertFalse(data["player_history_ledger"]["complete"])

    def test_partial_records_are_never_promoted_to_complete(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": make_records(3),
                "history_status": "partial_verified_history", "history_required_records": 10}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "INCOMPLETE")
        self.assertFalse(data["player_history_ledger"]["complete"])


    def test_explicit_provider_access_blocked_is_not_classified_as_retryable(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "espncricinfo_statsguru_failures": {
                "Player A": "ESPN Statsguru provider access blocked (HTTP 403); fallback outcome: denied"
            },
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": [],
                "history_status": "no_verified_records_in_checked_sources"}]}],
        }
        refresh_player_history_ledger(data)
        player = data["teams"][0]["players"][0]
        self.assertEqual(player["history_recovery"]["status"], "BLOCKED_PROVIDER")
        self.assertEqual(player["history_recovery"]["next_action"], "use_an_alternative_source_or_request_provider_access")
        self.assertFalse(data["player_history_ledger"]["complete"])

    def test_ledger_keeps_profile_and_statsguru_failures_separately(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "espncricinfo_profile_failures": {"Player A": "profile blocked HTTP 403"},
            "espncricinfo_statsguru_failures": {"Player A": "Statsguru maintenance page"},
            "espncricinfo_direct_failures": {"Player A": "aggregate should not hide ownership"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": [],
                "history_status": "no_verified_records_in_checked_sources"}]}],
        }
        refresh_player_history_ledger(data)
        failures = data["teams"][0]["players"][0]["history_recovery"]["provider_failures"]
        self.assertEqual(failures["ESPNcricinfo profile collector"], "profile blocked HTTP 403")
        self.assertEqual(failures["ESPNcricinfo Statsguru"], "Statsguru maintenance page")
        self.assertNotIn("ESPNcricinfo", failures)

    def test_google_discovery_401_403_and_challenge_are_provider_blocked(self):
        cases = (
            "search_blocked_401: Google refused discovery (unauthorized).",
            "search_blocked_403: Google refused discovery.",
            "search_challenge: Google returned CAPTCHA or unusual-traffic markup.",
            "search_challenge_consent: Google returned a consent/challenge page.",
        )
        for message in cases:
            with self.subTest(message=message):
                data = {
                    "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
                    "google_player_history_failures": {"Player A": message},
                    "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": [],
                        "history_status": "no_verified_records_in_checked_sources"}]}],
                }
                refresh_player_history_ledger(data)
                player = data["teams"][0]["players"][0]
                self.assertEqual(player["history_recovery"]["status"], "BLOCKED_PROVIDER")

    def test_urllib_http_error_401_unauthorized_from_profile_collector_is_blocked(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "espncricinfo_profile_failures": {"Player A": "HTTP Error 401: Unauthorized"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": [],
                "history_status": "no_verified_records_in_checked_sources"}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "BLOCKED_PROVIDER")

    def test_urllib_http_error_403_forbidden_is_provider_blocked(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "espncricinfo_profile_failures": {"Player A": "HTTP Error 403: Forbidden"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": [],
                "history_status": "no_verified_records_in_checked_sources"}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "BLOCKED_PROVIDER")

    def test_statsguru_unauthorized_401_is_provider_blocked(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "espncricinfo_statsguru_failures": {"Player A": "ESPN Statsguru unauthorized (HTTP 401); denied"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": [],
                "history_status": "no_verified_records_in_checked_sources"}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "BLOCKED_PROVIDER")


if __name__ == "__main__":
    unittest.main()
