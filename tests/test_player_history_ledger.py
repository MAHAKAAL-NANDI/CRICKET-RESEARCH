import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import update_player_history_ledger as ledger_module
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


class PlayerHistoryLedgerTests(unittest.TestCase):
    def test_partial_player_is_persisted_as_retry_required_on_provider_throttle(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "google_player_history_failures": {"Player A": "Google returned no usable candidates"},
            "espncricinfo_direct_failures": {"Player A": "HTTP Error 403: Forbidden"},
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
                "source_url": "https://www.cricinfo.com/cricketers/player-a-123",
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
                        "target_match_key": "a|b|2026-12-30|||", "status": "COMPLETE",
                        "verified_records": 10, "required_records": 10}}]},
                {"name": "B", "players": [{"name": "Player B", "recent_matches": make_records(4),
                    "history_status": "partial_verified_history", "history_recovery": {
                        "target_match_key": "a|b|2026-12-30|||", "status": "RETRY_REQUIRED",
                        "verified_records": 4, "required_records": 10}}]},
            ],
            "player_history_ledger": {
                "target_match_key": "a|b|2026-12-30|||", "published_squad_player_count": 2,
                "status_counts": {"COMPLETE": 1, "AUDITED_SHORT_CAREER": 0,
                    "INCOMPLETE": 0, "RETRY_REQUIRED": 1, "IDENTITY_UNVERIFIED": 0},
                "complete": False,
            },
        }
        ok, reason = validate_player_history_ledger(data)
        self.assertFalse(ok)
        self.assertIn("ledger is incomplete", reason)

    def test_partial_records_are_never_promoted_to_complete(self):
        data = {
            "target_match": {"team_1": "A", "team_2": "B", "date": "2026-12-30"},
            "teams": [{"name": "A", "players": [{"name": "Player A", "recent_matches": make_records(3),
                "history_status": "partial_verified_history", "history_required_records": 10}]}],
        }
        refresh_player_history_ledger(data)
        self.assertEqual(data["teams"][0]["players"][0]["history_recovery"]["status"], "INCOMPLETE")
        self.assertFalse(data["player_history_ledger"]["complete"])


    def test_fixture_binding_covers_all_six_identity_fields(self):
        active = {
            "target_match": {
                "team_1": "Sydney Sixers", "team_2": "Adelaide Strikers",
                "date": "2027-01-03", "venue": "Manuka Oval",
                "time": "13:45 IST", "format": "T20",
            }
        }
        with tempfile.TemporaryDirectory() as directory:
            fixture_path = Path(directory) / "fixture.json"
            fixture_path.write_text(json.dumps(active), encoding="utf-8")
            self.assertEqual(ledger_module.fixture_key(active).split("|"), [
                "sydney sixers", "adelaide strikers", "2027-01-03",
                "manuka oval", "13:45 ist", "t20",
            ])
            for field in ledger_module.FIXTURE_FIELDS:
                changed = json.loads(json.dumps(active))
                changed["target_match"][field] = "different value"
                ok, reason = ledger_module.validate_active_fixture_binding(changed, fixture_path)
                self.assertFalse(ok, field)
                self.assertIn(field + " mismatch", reason)

    def test_writer_and_validator_share_six_field_fixture_binding(self):
        data = {
            "target_match": {
                "team_1": "Sydney Sixers", "team_2": "Adelaide Strikers",
                "date": "2027-01-03", "venue": "Manuka Oval",
                "time": "13:45 IST", "format": "T20",
            },
            "teams": [
                {"name": team, "players": [{
                    "name": f"{team} Player",
                    "recent_matches": make_records(10),
                    "history_status": "complete_last_10",
                    "history_required_records": 10,
                }]}
                for team in ("Sydney Sixers", "Adelaide Strikers")
            ],
        }
        refresh_player_history_ledger(data, "2027-01-02T00:00:00Z")
        valid, reason = validate_player_history_ledger(data)
        self.assertTrue(valid, reason)

        for field in ledger_module.FIXTURE_FIELDS:
            with self.subTest(mutated_field=field):
                changed = json.loads(json.dumps(data))
                changed["target_match"][field] = "mutated fixture value"
                valid, reason = validate_player_history_ledger(changed)
                self.assertFalse(valid)
                self.assertIn("different fixture or is missing", reason)

    def test_wellington_to_sydney_fixture_swap_fails_closed_without_rewriting_research_file(self):
        stale_research = {
            "target_match": {
                "team_1": "Wellington Blaze", "team_2": "Otago Sparks",
                "date": "2027-01-02", "venue": "Cello Basin Reserve, Wellington",
                "time": "05:00 IST", "format": "T20",
            },
            "teams": [{"name": "Wellington Blaze", "players": [{"name": "Old player"}]}],
        }
        active_fixture = {
            "target_match": {
                "team_1": "Sydney Sixers", "team_2": "Adelaide Strikers",
                "date": "2027-01-03", "venue": "Corroboree Group Manuka Oval, Canberra",
                "time": "13:45 IST", "format": "T20",
            }
        }
        with tempfile.TemporaryDirectory() as directory:
            research_path = Path(directory) / "research.json"
            fixture_path = Path(directory) / "fixture.json"
            original = json.dumps(stale_research, indent=2).encode("utf-8")
            research_path.write_bytes(original)
            fixture_path.write_text(json.dumps(active_fixture), encoding="utf-8")
            with patch.object(ledger_module, "DATA", research_path), patch.object(ledger_module, "FIXTURE", fixture_path):
                with self.assertRaisesRegex(SystemExit, "team_1 mismatch"):
                    ledger_module.main()
            self.assertEqual(research_path.read_bytes(), original)
            self.assertFalse(list(Path(directory).glob("*.tmp")))

if __name__ == "__main__":
    unittest.main()
