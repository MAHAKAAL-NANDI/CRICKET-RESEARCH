import hashlib
import unittest
from datetime import datetime, timezone

from scripts.history_verification import (
    build_verification,
    history_key,
    verify_record,
    verified_records,
)


def make_row(provider="cricket_australia", source=None, match_id="ca_fixture_42", player="Test Player"):
    source = source or "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=42"
    row = {
        "date": "2026-12-20",
        "opponent": "Sydney Thunder",
        "format": "T20",
        "gender": "male",
        "match_id": match_id,
        "source": source,
        "player_name": player,
        "batting": {"runs": 12, "balls": 9},
        "bowling": {"status": "did_not_bowl"},
    }
    row["verification"] = build_verification(
        provider, source, b'{"fixtureId":42,"scorecard":"raw response"}',
        datetime.now(timezone.utc).isoformat(), row, player,
    )
    return row


class HistoryVerificationTests(unittest.TestCase):
    def test_hash_is_computed_from_exact_fetched_bytes(self):
        raw = b'{"fixtureId":42,"scorecard":"raw response"}'
        row = make_row()
        self.assertEqual(row["verification"]["content_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertTrue(verify_record(row, "Test Player")[0])

    def test_tampered_retained_bytes_fail_hash_verification(self):
        row = make_row()
        row["verification"]["content_base64"] = "eyJ0YW1wZXJlZCI6dHJ1ZX0="
        self.assertFalse(verify_record(row, "Test Player")[0])

    def test_missing_retained_bytes_fail_closed(self):
        row = make_row()
        row["verification"].pop("content_base64")
        self.assertFalse(verify_record(row, "Test Player")[0])

    def test_missing_evidence_is_unverified(self):
        row = make_row()
        row.pop("verification")
        self.assertFalse(verify_record(row, "Test Player")[0])

    def test_provider_and_source_host_must_match(self):
        row = make_row(source="https://example.com/scorecard")
        self.assertFalse(verify_record(row, "Test Player")[0])

    def test_evidence_must_match_player_and_match_fields(self):
        row = make_row()
        row["verification"]["player_name"] = "Different Player"
        self.assertFalse(verify_record(row, "Test Player")[0])
        row = make_row()
        row["verification"]["date"] = "2026-12-19"
        self.assertFalse(verify_record(row, "Test Player")[0])

    def test_cricket_australia_match_id_must_match_url(self):
        row = make_row(match_id="ca_fixture_999")
        self.assertFalse(verify_record(row, "Test Player")[0])

    def test_invalid_digest_and_timestamp_are_rejected(self):
        row = make_row()
        row["verification"]["content_sha256"] = "a" * 63
        self.assertFalse(verify_record(row, "Test Player")[0])
        row = make_row()
        row["verification"]["retrieved_at"] = "not-a-timestamp"
        self.assertFalse(verify_record(row, "Test Player")[0])

    def test_same_appearance_from_two_providers_counts_once(self):
        ca = make_row()
        cricbuzz = make_row(
            provider="cricbuzz",
            source="https://www.cricbuzz.com/live-cricket-scorecard/42/test",
            match_id="cricbuzz-42",
        )
        rows = verified_records([ca, cricbuzz], "Test Player", target_gender="male")
        self.assertEqual(len(rows), 1)
        self.assertEqual(history_key(rows[0]), history_key(ca))

    def test_wrong_gender_and_non_t20_rows_do_not_count(self):
        row = make_row()
        row["gender"] = "female"
        row["verification"]["player_name"] = "Test Player"
        self.assertEqual(verified_records([row], "Test Player", target_gender="male"), [])
        row = make_row()
        row["format"] = "ODI"
        self.assertEqual(verified_records([row], "Test Player", target_gender="male"), [])


if __name__ == "__main__":
    unittest.main()
