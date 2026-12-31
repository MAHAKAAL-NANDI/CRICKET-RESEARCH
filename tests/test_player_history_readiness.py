import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from validate_research_ready import validate_player_history_coverage

class PlayerHistoryReadinessTests(unittest.TestCase):
    def test_empty_history_is_not_complete_even_if_sources_were_checked(self):
        player = {
            "name": "Example Player",
            "history_required_records": 10,
            "recent_matches": [],
            "history_status": "no_verified_records_in_checked_sources",
            "history_checked_at": "2026-12-24T08:00:00+00:00",
            "history_sources_checked": ["Cricsheet", "OpenCricket"],
        }
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("no verified player-history records", reason)

    def test_sourced_partial_history_is_blocked(self):
        player = {
            "name": "Example Player",
            "history_required_records": 10,
            "recent_matches": [{"match_id": "m1"}],
            "history_status": "partial_verified_history",
            "history_checked_at": "2026-12-24T08:00:00+00:00",
            "history_sources_checked": ["Cricsheet"],
        }
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("partial histories block report readiness", reason)

    def test_verified_no_prior_appearances_is_accepted_only_with_two_source_proof(self):
        player = {
            "name": "Debutant",
            "history_required_records": 10,
            "recent_matches": [],
            "history_status": "no_prior_appearances_confirmed",
            "history_checked_at": "2026-12-24T08:00:00+00:00",
            "history_sources_checked": ["Official board player profile", "Independent career statistics"],
            "history_identity_corroboration": {
                "stable_player_id": "ca-debutant-123", "player_name": "Debutant",
                "date_of_birth": "2004-01-01", "team": "Example Team", "country": "Example Country",
                "source_evidence": [
                    {"source_url": "https://apiv2.cricket.com.au/web/players?playerIds=ca-debutant-123",
                     "source_player_id": "ca-debutant-123",
                     "retrieved_at": "2026-12-24T08:00:00Z",
                     "response_body": '{"players":[{"id":"ca-debutant-123","displayName":"Debutant","dob":"2004-01-01"}]}',
                     "content_sha256": __import__("hashlib").sha256(
                         b'{"players":[{"id":"ca-debutant-123","displayName":"Debutant","dob":"2004-01-01"}]}'
                     ).hexdigest()},
                    {"source_url": "https://www.cricbuzz.com/profiles/456/debutant",
                     "source_player_id": "456",
                     "retrieved_at": "2026-12-24T08:01:00Z",
                     "response_body": "<html><h1>Debutant</h1>Born January 01, 2004 Example Team Example Country</html>",
                     "content_sha256": __import__("hashlib").sha256(
                         b"<html><h1>Debutant</h1>Born January 01, 2004 Example Team Example Country</html>"
                     ).hexdigest()},
                ],
            },
            "history_no_appearances_evidence": [
                {"source_url":"https://apiv2.cricket.com.au/web/players?playerIds=ca-debutant-123","source_name":"Official board player profile",
                 "player_name":"Debutant","career_t20_appearances":0,"match_ids":[],
                 "finding":"No senior T20 appearances recorded","content_sha256":"a"*64,"retrieved_at":"2026-12-24T08:00:00Z"},
                {"source_url":"https://www.cricbuzz.com/profiles/456/debutant","source_name":"Independent career statistics",
                 "player_name":"Debutant","career_t20_appearances":0,"match_ids":[],
                 "finding":"No senior T20 appearances recorded","content_sha256":"b"*64,"retrieved_at":"2026-12-24T08:01:00Z"},
            ],
        }
        valid, reason = validate_player_history_coverage(player)
        self.assertTrue(valid, reason)

    def test_supplemental_collectors_research_published_squads_before_xi(self):
        root = Path(__file__).resolve().parents[1]
        paths = [
            "scripts/fetch_cricbuzz_player_histories.py",
            "scripts/fetch_opencricket_profiles.py",
            "scripts/fetch_bigballsdata_histories.py",
            "scripts/fetch_cricket_australia_histories.py",
            "scripts/fetch_tigzig_odi_histories.py",
        ]
        for relative in paths:
            with self.subTest(collector=relative):
                source = (root / relative).read_text(encoding="utf-8")
                self.assertNotIn("deferred until first-party official XI verification", source.casefold())
                self.assertNotIn("deferred_until_official_xi", source.casefold())
                self.assertNotIn("return 0\n    target = data.get(\"target_match\")", source)



    def test_identity_corroboration_requires_source_bound_provider_ids_and_claims(self):
        import hashlib, json
        from validate_research_ready import _has_identity_corroboration

        player_name="Example Player"
        dob="2000-01-01"
        stable_id="ca-123"
        official_body=json.dumps({"players":[{"id":stable_id,"displayName":player_name,"dob":dob}]})
        independent_body=(
            "<html><h1>Example Player</h1><div>Born January 01, 2000</div>"
            "<div>Example Team</div><div>Example Country</div></html>"
        )
        def evidence(url,source_id,body,retrieved):
            return {"source_url":url,"source_player_id":source_id,
                    "response_body":body,"content_sha256":hashlib.sha256(body.encode()).hexdigest(),
                    "retrieved_at":retrieved}
        official=evidence("https://apiv2.cricket.com.au/web/players?playerIds=ca-123",
                          stable_id,official_body,"2026-12-24T08:00:00Z")
        independent=evidence("https://www.cricbuzz.com/profiles/456/example-player",
                             "456",independent_body,"2026-12-24T08:01:00Z")
        base={"stable_player_id":stable_id,"player_name":player_name,"date_of_birth":dob,
              "team":"Example Team","country":"Example Country"}
        good={**base,"source_evidence":[official,independent]}
        self.assertTrue(_has_identity_corroboration({"history_identity_corroboration":good}))

        bad_cases=[
            {**good,"source_evidence":[{**official,"content_sha256":"a"*64},independent]},
            {**good,"source_evidence":[{**official,"source_player_id":"wrong-id"},independent]},
            {**good,"source_evidence":[official,{**independent,"source_url":"https://attacker.example/profiles/456/example-player"}]},
            {**good,"source_evidence":[official,{**independent,"source_url":"https://www.cricbuzz.com/profiles/999/example-player"}]},
            {**good,"source_evidence":[official,{**independent,"response_body":"<html>wrong team</html>"}]},
            {**good,"source_evidence":[official,{**independent,"retrieved_at":"not-a-time"}]},
            {**base,"source_urls":[official["source_url"],independent["source_url"]]},
        ]
        for identity in bad_cases:
            with self.subTest(identity=identity):
                self.assertFalse(_has_identity_corroboration({"history_identity_corroboration":identity}))


if __name__ == "__main__":
    unittest.main()
