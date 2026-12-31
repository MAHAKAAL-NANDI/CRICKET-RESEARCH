import unittest

from scripts.history_provenance import canonicalize_history_record, is_complete_history_provenance


class HistoryProvenanceTests(unittest.TestCase):
    def test_cricsheet_host_overrides_inaccurate_provider_label(self):
        row = canonicalize_history_record({
            "match_id": "cricsheet-123", "date": "2026-12-01",
            "source": "https://cricsheet.org/downloads/all_json.zip",
            "source_name": "Cricket Australia official scorecard",
            "batting": {"runs": 4}, "bowling": {"status": "did_not_bowl"},
        }, "2026-12-25T00:00:00Z")
        self.assertEqual(row["source_name"], "Cricsheet T20 archive")
        self.assertEqual(row["source_url"], row["source"])
        self.assertEqual(row["match_date"], row["date"])
        # A player-level verification timestamp is not evidence that this
        # individual scorecard was retrieved at that time.
        self.assertNotIn("fetched_at", row)
        self.assertFalse(is_complete_history_provenance(row))

    def test_known_provider_hosts_get_canonical_source_names(self):
        cases = [
            ("https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40736", "Cricket Australia official scorecard"),
            ("https://m.cricbuzz.com/live-cricket-scorecard/123/test", "Cricbuzz scorecard"),
            ("https://www.espncricinfo.com/series/example/scorecard/123", "ESPNcricinfo scorecard"),
            ("https://stats.espncricinfo.com/ci/engine/player/123.html", "ESPNcricinfo scorecard"),
            ("https://www.pcb.com.pk/pakistan-shaheens-tour-to-australia-202425/match/35669.html", "Pakistan Cricket Board official scorecard"),
            ("https://core.espncricinfo.com/series/example/scorecard/123", "ESPNcricinfo scorecard"),
        ]
        for url, expected in cases:
            with self.subTest(url=url):
                source_record = {
                    "match_id": "match-1", "date": "2026-12-01", "source": url,
                    "fetched_at": "2026-12-25T00:00:00Z",
                    "batting": {"runs": 4}, "bowling": {"status": "did_not_bowl"},
                }
                row = canonicalize_history_record(
                    source_record, "2026-12-25T00:00:00Z"
                )
                self.assertEqual(row["source_name"], expected)
                if "espncricinfo.com" in url:
                    # Every ESPN subdomain is recognized, but no ESPN row is
                    # readiness evidence until fetched bytes can be verified.
                    self.assertFalse(is_complete_history_provenance(row))
                else:
                    self.assertTrue(is_complete_history_provenance(row))

    def test_unknown_host_requires_explicit_source_name(self):
        row = canonicalize_history_record({
            "match_id": "match-1", "date": "2026-12-01",
            "source": "https://unknown-scorecards.example/match/1",
            "batting": {"runs": 4}, "bowling": {"status": "did_not_bowl"},
        }, "2026-12-25T00:00:00Z")
        self.assertFalse(is_complete_history_provenance(row))

    def test_rejects_missing_or_naive_or_future_timestamp(self):
        base = {
            "match_id": "match-1", "source_url": "https://scores.example/match/1",
            "source_name": "Example scorecard", "match_date": "2026-12-01",
        }
        for timestamp in ("", "2026-12-25T00:00:00", "2099-12-25T00:00:00Z"):
            with self.subTest(timestamp=timestamp):
                self.assertFalse(is_complete_history_provenance({**base, "fetched_at": timestamp}))

    def test_trailing_dot_and_idna_espn_hosts_are_rejected(self):
        urls = (
            "https://www.espncricinfo.com./series/example/scorecard/123",
            "https://ｅｓｐｎｃｒｉｃｉｎｆｏ.com/series/example/scorecard/123",
        )
        for url in urls:
            with self.subTest(url=url):
                row = canonicalize_history_record({
                    "match_id": "espn_scorecard:123", "date": "2026-12-01",
                    "source": url, "fetched_at": "2026-12-25T00:00:00Z",
                    "batting": {"runs": 4}, "bowling": {"wickets": 0},
                })
                self.assertFalse(is_complete_history_provenance(row))

    def test_rejects_insecure_or_credential_bearing_source_urls(self):
        base = {
            "match_id": "match-1", "source_name": "Example scorecard",
            "match_date": "2026-12-01", "fetched_at": "2026-12-25T00:00:00Z",
        }
        for url in ("http://scores.example/match/1", "https://user:pass@scores.example/match/1",
                    "https://scores.example/match path"):
            with self.subTest(url=url):
                self.assertFalse(is_complete_history_provenance({**base, "source_url": url}))


if __name__ == "__main__":
    unittest.main()
