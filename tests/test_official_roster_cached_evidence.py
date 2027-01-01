import hashlib
import json
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

from scripts.fetch_match_squads import verify_official_roster_bundle


ROOT = Path(__file__).resolve().parents[1]


def unavailable_page(url):
    raise RuntimeError("HTTP 429: official page temporarily unavailable")


class OfficialRosterCachedEvidenceTests(unittest.TestCase):
    def test_fixture_roster_bundle_has_recent_hash_verified_official_excerpts(self):
        fixture = json.loads((ROOT / "data" / "fixture.json").read_text(encoding="utf-8"))
        target = fixture["target_match"]
        bundle = target["official_roster_bundle"]
        expected = (target["team_1"], target["team_2"])
        normalized, evidence = verify_official_roster_bundle(
            bundle, target, expected, fetch_page=unavailable_page
        )
        self.assertEqual(len(normalized["Wellington Blaze"]), 19)
        self.assertEqual(len(normalized["Otago Sparks"]), 18)
        self.assertEqual(evidence["cached_pages_used"], 5)
        self.assertFalse(evidence["live_refresh_verified"])
        self.assertTrue(evidence["bundle_verified"])
        for source in bundle["sources"]:
            cached = source["cached_evidence"]
            self.assertEqual(
                hashlib.sha256(cached["page_text"].encode("utf-8")).hexdigest(),
                cached["source_sha256"],
            )
            self.assertEqual(cached["content_scope"], "verified_text_excerpt")

    def test_expired_cached_official_page_is_rejected(self):
        fixture = json.loads((ROOT / "data" / "fixture.json").read_text(encoding="utf-8"))
        target = fixture["target_match"]
        bundle = json.loads(json.dumps(target["official_roster_bundle"]))
        old = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
        for source in bundle["sources"]:
            source["cached_evidence"]["retrieved_at"] = old
        with self.assertRaises(SystemExit):
            verify_official_roster_bundle(
                bundle, target, (target["team_1"], target["team_2"]), fetch_page=unavailable_page
            )

    def test_cached_official_page_hash_tampering_is_rejected(self):
        fixture = json.loads((ROOT / "data" / "fixture.json").read_text(encoding="utf-8"))
        target = fixture["target_match"]
        bundle = json.loads(json.dumps(target["official_roster_bundle"]))
        bundle["sources"][0]["cached_evidence"]["source_sha256"] = "0" * 64
        with self.assertRaises(SystemExit):
            verify_official_roster_bundle(
                bundle, target, (target["team_1"], target["team_2"]), fetch_page=unavailable_page
            )


if __name__ == "__main__":
    unittest.main()
