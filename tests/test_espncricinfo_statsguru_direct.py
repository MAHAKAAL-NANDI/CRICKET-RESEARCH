import unittest

from scripts.fetch_espncricinfo_statsguru_direct import (
    finalize_history_rows, load_player, resolve_player_id,
    statsguru_identity_name_matches, fetch, _provenance_complete_scorecard_records,
)
from scripts.espn_failure_diagnostics import (
    PROFILE_FAILURES_KEY, STATSGURU_FAILURES_KEY, build_espn_failure_view,
)

class ESPNStatsguruHistoryNormalizationTests(unittest.TestCase):
    def test_unicode_name_normalization_does_not_collapse_accented_names(self):
        from scripts.espn_profile_registry import norm
        import unicodedata
        nfc = "Mátt"
        nfd = unicodedata.normalize("NFD", nfc)
        self.assertEqual(norm(nfc), norm(nfd))
        self.assertNotEqual(norm("Mohammad Nabí"), norm("Mohammad Nabi"))
        from scripts.espn_profile_registry import identity_name_matches
        self.assertFalse(identity_name_matches("Mitchperry HOME", "Mitch Perry"))

    def test_batting_only_rows_get_explicit_did_not_bowl_status(self):
        rows = [{
            "date": "2026-12-20",
            "opponent": "Opponent",
            "match_id": "espn:2026-12-20|opponent",
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
            "sources": [],
            "batting": {"runs": 24},
            "bowling": {},
        }]
        normalized, count = finalize_history_rows(rows)
        self.assertEqual(count, 0)
        self.assertEqual(normalized[0]["bowling"], {"status": "did_not_bowl"})
        self.assertEqual(normalized[0]["gender"], "male")
        self.assertEqual(normalized[0]["format"], "T20")
        self.assertIn(normalized[0]["source"], normalized[0]["sources"])

    def test_bowling_only_rows_get_explicit_did_not_bat_status(self):
        rows = [{
            "date": "2026-12-19",
            "opponent": "Opponent",
            "match_id": "espn_scorecard:987654",
            "source": "https://www.espncricinfo.com/series/example/scorecard/987654/full-scorecard",
            "batting": {},
            "bowling": {"wickets": 2},
        }]
        normalized, count = finalize_history_rows(rows)
        self.assertEqual(count, 0, "ESPN profile/Statsguru evidence is diagnostic-only")
        self.assertEqual(normalized[0]["batting"], {"status": "did_not_bat"})

    def test_finalize_history_rows_never_counts_profile_summary_shape(self):
        row = {
            "date": "2026-12-19", "opponent": "Opponent",
            "match_id": "espn_scorecard:987654",
            "source": "https://www.espncricinfo.com/series/example/full-scorecard/987654",
            "source_name": "ESPNcricinfo scorecard",
            "match_date": "2026-12-19", "fetched_at": "2026-12-20T12:00:00Z",
            "batting": {"runs": 22}, "bowling": {"wickets": 1},
        }
        _, count = finalize_history_rows([row])
        self.assertEqual(count, 0)

    def test_final_normalizer_downgrades_stale_complete_status_for_six_records(self):
        from scripts.enforce_t20_histories import normalize_histories
        from scripts.validate_research_ready import validate_player_history_coverage

        key = "India|Sri Lanka|2026-12-27"
        player = {
            "name": "Example Player",
            "history_required_records": 10,
            "history_verified_records": 6,
            "history_status": "complete_last_10",
            "recent_matches": [{
                "date": f"2026-12-{day:02d}",
                "opponent": f"Opponent {day}",
                "format": "T20",
                "gender": "male",
                "match_id": f"m{day}",
                "source": f"https://cricsheet.org/matches/m{day}",
                "fetched_at": "2026-12-27T12:00:00+00:00",
                "batting": {"runs": day},
                "bowling": {"status": "did_not_bowl"},
            } for day in range(1, 7)],
        }
        data = {
            "target_match": {
                "team_1": "India", "team_2": "Sri Lanka",
                "date": "2026-12-27", "format": "T20I",
            },
            "cricsheet_history_target_key": key,
            "cricsheet_history_checked_at": "2026-12-27T12:00:00+00:00",
            "teams": [{"name": "India", "players": [player]}],
        }
        normalize_histories(data, mark=True, checked="2026-12-27T12:00:00+00:00")
        self.assertEqual(player["history_status"], "partial_verified_history")
        self.assertEqual(player["history_verified_records"], 6)
        valid, reason = validate_player_history_coverage(player)
        self.assertFalse(valid)
        self.assertIn("partial histories block report readiness", reason)

    def test_verified_record_filter_retains_only_provenance_complete_scorecards(self):
        complete = {
            "date": "2026-12-20", "opponent": "A", "match_id": "scorecard-1",
            "source": "https://cricsheet.org/matches/a", "source_url": "https://cricsheet.org/matches/a",
            "source_name": "Cricsheet T20 archive", "fetched_at": "2026-12-20T12:00:00Z",
            "batting": {"runs": 20}, "bowling": {"status": "did_not_bowl"},
        }
        incomplete = dict(complete, source_url="", source_name="", fetched_at="")
        no_opponent = dict(complete, opponent="")
        filtered = _provenance_complete_scorecard_records([complete, incomplete, no_opponent])
        self.assertEqual(filtered, [complete])
        self.assertEqual(len(filtered), 1)

    def test_zero_records_never_become_complete(self):
        normalized, count = finalize_history_rows([])
        self.assertEqual(normalized, [])
        self.assertEqual(count, 0)

    def test_rows_on_or_after_fixture_date_are_excluded(self):
        rows = [{
            "date": day,
            "opponent": "Opponent",
            "match_id": "espn:" + day,
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
            "batting": {"runs": 10},
            "bowling": {"status": "did_not_bowl"},
        } for day in ("2026-12-25", "2026-12-27", "2026-12-28")]
        normalized, count = finalize_history_rows(rows, before_date="2026-12-27")
        self.assertEqual(count, 0)
        self.assertEqual([row["date"] for row in normalized], ["2026-12-25"])

    def test_history_is_capped_at_latest_ten_records(self):
        rows = [{
            "date": f"2026-12-{day:02d}",
            "opponent": f"Opponent {day}",
            "match_id": f"espn:{day}",
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
            "batting": {"runs": day},
            "bowling": {"status": "did_not_bowl"},
        } for day in range(1, 13)]
        normalized, count = finalize_history_rows(rows)
        self.assertEqual(len(normalized), 10)
        self.assertEqual(count, 0)
        self.assertEqual(normalized[0]["date"], "2026-12-12")

    def test_verified_local_registry_resolves_anlezark_without_google(self):
        from unittest.mock import patch

        with patch("scripts.fetch_espncricinfo_statsguru_direct.load_player_meta_rows", return_value=[]):
            with patch("scripts.fetch_espncricinfo_statsguru_direct.resolve_player_id_google", side_effect=AssertionError("Google fallback must not run")):
                self.assertEqual(resolve_player_id("Austin Anlezark"), "1357425")
                self.assertEqual(resolve_player_id("Liam Blackford"), "1295849")

    def test_statsguru_owned_failure_clear_preserves_profile_owned_failure(self):
        data = {
            PROFILE_FAILURES_KEY: {"Hamish McKenzie": "ESPN profile collector HTTP 403", "Mitch Perry": "profile blocked"},
            STATSGURU_FAILURES_KEY: {"Hamish McKenzie": "old Statsguru failure", "Tom Straker": "batting table missing"},
        }
        data[STATSGURU_FAILURES_KEY] = {"Austin Anlezark": "current Statsguru failure"}
        merged = build_espn_failure_view(data)
        self.assertEqual(merged["Hamish McKenzie"], "ESPN profile collector HTTP 403")
        self.assertEqual(merged["Mitch Perry"], "profile blocked")
        self.assertNotIn("Tom Straker", merged)
        self.assertEqual(merged["Austin Anlezark"], "current Statsguru failure")

    def test_statsguru_page_identity_mismatch_fails_closed(self):
        from unittest.mock import patch

        player = {"name": "Austin Anlezark", "espncricinfo_id": "1357425"}
        synthetic = "<html><head><title>Different Player | ESPNcricinfo</title></head></html>"
        with patch("scripts.fetch_espncricinfo_statsguru_direct.fetch", return_value=synthetic):
            with self.assertRaisesRegex(RuntimeError, "page identity did not verify"):
                load_player(player, before_date="2026-12-31")

    def test_synthetic_espn_profile_heading_suffix_matches_exact_name(self):
        # Synthetic exact-identity examples; not a captured live page.
        self.assertTrue(statsguru_identity_name_matches("Austin Anlezark HOME", "Austin Anlezark"))
        self.assertTrue(statsguru_identity_name_matches(
            "Austin Anlezark Profile - Cricket Player Australia | Stats, Records, Video",
            "Austin Anlezark",
        ))
        self.assertFalse(statsguru_identity_name_matches("Austin Anlezarkson HOME", "Austin Anlezark"))
        self.assertFalse(statsguru_identity_name_matches("Different Player | ESPNcricinfo", "Austin Anlezark"))

    def test_statsguru_maintenance_page_is_diagnosed(self):
        from unittest.mock import patch

        player = {"name": "Austin Anlezark", "espncricinfo_id": "1357425"}
        with patch("scripts.fetch_espncricinfo_statsguru_direct.fetch", return_value="<html><body>This Page is under maintenance</body></html>"):
            with self.assertRaisesRegex(RuntimeError, "maintenance page"):
                load_player(player, before_date="2026-12-31")

    def test_statsguru_provider_blocks_are_not_bypassed_with_proxy(self):
        from unittest.mock import patch
        import urllib.error

        cases = ((401, "unauthorized"), (403, "provider access blocked"),
                 (429, "rate limited"), (503, "provider unavailable"))
        for status, label in cases:
            with self.subTest(status=status):
                original = urllib.error.HTTPError(
                    "https://stats.espncricinfo.com/page", status,
                    "Provider response", {}, None,
                )
                with patch("urllib.request.urlopen", side_effect=original) as urlopen:
                    with self.assertRaisesRegex(RuntimeError, label) as raised:
                        fetch("https://stats.espncricinfo.com/ci/engine/player/1357425.html?class=6")
                self.assertIn("HTTP " + str(status), str(raised.exception))
                self.assertEqual(urlopen.call_count, 1, "must not issue proxy fallback request")

    def test_synthetic_espn_profile_heading_fixture_verifies_identity(self):
        from pathlib import Path
        from scripts.fetch_espncricinfo_statsguru_direct import PlayerIdentityParser

        fixture = Path(__file__).parent / "fixtures" / "espn_profile_austin_anlezark_heading_synthetic.html"
        parser = PlayerIdentityParser()
        parser.feed(fixture.read_text(encoding="utf-8"))
        self.assertEqual(parser.identity_text, ["Austin Anlezark HOME"])
        self.assertTrue(any(statsguru_identity_name_matches(value, "Austin Anlezark")
                            for value in parser.identity_text))

    def test_direct_entrypoints_import_from_outside_repository_root(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        scripts = root / "scripts"
        with tempfile.TemporaryDirectory() as cwd:
            for filename in ("fetch_espn_player_histories.py", "fetch_espncricinfo_statsguru_direct.py"):
                script = scripts / filename
                probe = (
                    "import runpy,sys; "
                    f"sys.path.insert(0,{str(scripts)!r}); "
                    f"runpy.run_path({str(script)!r},run_name='entrypoint_import_probe')"
                )
                result = subprocess.run([sys.executable, "-c", probe], cwd=cwd,
                    capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("ModuleNotFoundError", result.stderr)

    def test_espn_profile_summary_without_scorecard_hash_is_not_complete_provenance(self):
        from scripts.history_provenance import is_complete_history_provenance

        summary = {
            "date": "2026-12-20", "opponent": "Opponent",
            "match_id": "espn_scorecard:98765",
            "source": "https://www.espncricinfo.com/series/example/scorecard/98765/full-scorecard",
            "source_url": "https://www.espncricinfo.com/series/example/scorecard/98765/full-scorecard",
            "source_name": "ESPNcricinfo scorecard",
            "fetched_at": "2026-12-20T12:00:00Z",
            "batting": {"runs": 34}, "bowling": {"status": "did_not_bowl"},
        }
        self.assertFalse(is_complete_history_provenance(summary))
        # A fabricated digest is not proof that scorecard bytes were fetched.
        fetched_scorecard = dict(summary, content_sha256="a" * 64)
        self.assertFalse(is_complete_history_provenance(fetched_scorecard))

    def test_statsguru_rows_are_diagnostics_only_and_do_not_change_readiness(self):
        from scripts.fetch_espncricinfo_statsguru_direct import store_statsguru_diagnostics

        player = {
            "name": "Player A",
            "recent_matches": [{"match_id": "independent-1"}],
            "history_status": "partial_verified_history",
            "history_verified_records": 1,
            "history_coverage_note": "1/10 verified",
        }
        before = {
            key: player[key] for key in (
                "recent_matches", "history_status",
                "history_verified_records", "history_coverage_note",
            )
        }
        rows = [{
            "date": "2026-12-20", "opponent": "Opponent",
            "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
            "batting": {"runs": 25}, "bowling": {},
        }]
        self.assertEqual(store_statsguru_diagnostics(player, rows), 1)
        self.assertEqual({key: player[key] for key in before}, before)
        self.assertEqual(len(player["espncricinfo_statsguru_innings_diagnostics"]), 1)
        diagnostic = player["espncricinfo_statsguru_innings_diagnostics"][0]
        self.assertIn("diagnostic_reason", diagnostic)
        self.assertEqual(diagnostic["identity_status"], "name_match_only_unverified")
        self.assertNotIn("match_id", diagnostic)
        self.assertNotIn("source_url", diagnostic)
        self.assertNotIn("fetched_at", diagnostic)

    def test_verified_count_preserves_mixed_source_scorecard_records(self):
        from scripts.history_provenance import is_complete_history_provenance

        mixed = [
            {
                "date": "2026-12-20", "match_date": "2026-12-20", "opponent": "A",
                "match_id": "scorecard-1", "source": "https://cricsheet.org/matches/a",
                "source_url": "https://cricsheet.org/matches/a", "source_name": "Cricsheet T20 archive",
                "fetched_at": "2026-12-20T12:00:00Z", "batting": {"runs": 20},
                "bowling": {"status": "did_not_bowl"},
            },
            {
                "date": "2026-12-19", "match_date": "2026-12-19", "opponent": "B",
                "match_id": "espn:innings-b",
                "source": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
                "source_url": "https://stats.espncricinfo.com/ci/engine/player/123.html?class=6",
                "source_name": "ESPNcricinfo scorecard",
                "fetched_at": "2026-12-20T12:00:00Z",
                "content_sha256": "a" * 64,
                "batting": {"runs": 12}, "bowling": {"status": "did_not_bowl"},
            },
        ]
        verified = sum(1 for record in mixed if is_complete_history_provenance(record)
            and record.get("opponent") and record.get("batting") and record.get("bowling"))
        self.assertEqual(verified, 1)

if __name__ == "__main__":
    unittest.main()
