import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import google_it_bridge as bridge
from scripts import venue_scorecard_collector as collector
from scripts.scorecard_validation import ScorecardCache


IDENTITY = {"venue_id": "12345", "venue_slug": "engie-stadium-sydney"}
TARGET = {
    "team_1": "Side A", "team_2": "Side B", "date": "2026-12-27",
    "venue": "ENGIE Stadium, Sydney, Australia", **IDENTITY,
}
URL = "https://www.espncricinfo.com/series/example/match/98765/example/full-scorecard"


def raw_record(**overrides):
    record = {
        "record_type": "innings_scorecard", "source_tier": "retrieved_scorecard",
        "validation_status": "verified", "match_id": "98765", "source_url": URL,
        "source": URL, "match_format": "T20", "match_gender": "male",
        "match_date": "2026-12-20", "match_result": "Side A won by 10 runs",
        "venue_id": IDENTITY["venue_id"], "venue_slug": IDENTITY["venue_slug"],
        "venue_name": "ENGIE Stadium", "dls_applied": False,
        "innings": [
            {"team": "Side A", "total_runs": 150, "wickets": 5, "legal_balls": 120},
            {"team": "Side B", "total_runs": 140, "wickets": 8, "legal_balls": 120},
        ],
    }
    record.update(overrides)
    return record


class GoogleITBridgeTests(unittest.TestCase):
    def test_google_redirect_is_unwrapped_after_html_unescape(self):
        href = "https://www.google.com/url?q=https%3A%2F%2Fwww.espncricinfo.com%2Fseries%2Fx%2Fmatch%2F98765%2Fx%2Ffull-scorecard%3Futm_source%3Dgoogle%26gclid%3Dabc"
        self.assertEqual(
            bridge.canonical_scorecard_url(href),
            "https://www.espncricinfo.com/series/x/match/98765/x/full-scorecard",
        )

    def test_canonical_url_rejects_http_lookalikes_and_non_scorecards(self):
        self.assertEqual(bridge.canonical_scorecard_url("http://www.espncricinfo.com/x/full-scorecard"), "")
        self.assertEqual(bridge.canonical_scorecard_url("https://espncricinfo.com.evil.test/x/full-scorecard"), "")
        self.assertEqual(bridge.canonical_scorecard_url("https://www.espncricinfo.com/news/example"), "")

    def test_missing_venue_identity_does_not_block_google_h2h_or_team_form_gap_fill(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture.json"
            research = root / "research.json"
            target = {**TARGET, "venue_id": "The-Gabba"}
            fixture.write_text(json.dumps({"target_match": target}))
            original = {
                "target_match": target,
                "h2h_last_5": [],
                "team_last_5": {"Side A": [], "Side B": []},
                "venue_last_10_matches": [],
            }
            research.write_text(json.dumps(original))
            record = raw_record()
            collected = {
                "scorecard_records": [record], "records": [],
                "qualifying_records": [], "candidate_url_count": 1,
                "retrieved_scorecard_count": 1, "ground_stats": None,
                "status": "invalid_venue_identity",
            }
            with patch.object(bridge, "discover_scorecard_urls", return_value=[URL]), patch.object(
                bridge, "collect_from_discovered_urls", return_value=collected
            ):
                result = bridge.run_bridge(fixture, research, root / "cache.sqlite")
            saved = json.loads(research.read_text())
            self.assertEqual(result["status"], "panels_only_venue_identity_missing")
            self.assertEqual(result["exit_code"], 0)
            self.assertEqual(saved["google_scorecard_import"]["venue_identity_status"],
                             "invalid_venue_identity")
            self.assertEqual(saved["google_panel_scorecard_import"]["h2h_count"], 1)
            self.assertEqual(saved["google_panel_scorecard_import"]["team_form_counts"],
                             {"Side A": 1, "Side B": 1})
            self.assertEqual(saved["venue_last_10_matches"], [])
            self.assertFalse(saved["google_panel_scorecard_import"]["same_ground"]["verified"])

    def test_venue_identity_can_be_derived_from_two_exact_validated_scorecards(self):
        first = raw_record(
            match_id="98765", venue_id="291", venue_slug="manuka-oval-canberra",
            venue_name="Manuka Oval, Canberra",
        )
        second_url = "https://www.espncricinfo.com/series/example/match/98766/example-two/full-scorecard"
        second = raw_record(
            match_id="98766", source_url=second_url, source=second_url,
            venue_id="291", venue_slug="manuka-oval-canberra",
            venue_name="Manuka Oval, Canberra",
        )
        self.assertEqual(
            bridge._derive_venue_identity_from_scorecards(
                [first, second], "Corroboree Group Manuka Oval, Canberra"
            ),
            {"venue_id": "291", "venue_slug": "manuka-oval-canberra"},
        )
        self.assertIsNone(
            bridge._derive_venue_identity_from_scorecards([first], "Manuka Oval, Canberra")
        )
        self.assertIsNone(
            bridge._derive_venue_identity_from_scorecards(
                [first, dict(second, venue_id="292")], "Manuka Oval, Canberra"
            )
        )
        self.assertIsNone(
            bridge._derive_venue_identity_from_scorecards(
                [first, dict(second, venue_name="Junction Oval, Melbourne")],
                "Manuka Oval, Canberra",
            )
        )

    def test_bridge_persists_venue_identity_from_validated_scorecards_when_fixture_omits_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture.json"
            research = root / "research.json"
            target = {k: TARGET[k] for k in ("team_1", "team_2", "date", "venue")}
            target["venue"] = "Corroboree Group Manuka Oval, Canberra"
            target["format"] = "T20"
            fixture.write_text(json.dumps({"target_match": target}))
            research.write_text(json.dumps({
                "target_match": target,
                "venue_last_10_matches": [],
                "h2h_last_5": [],
                "team_last_5": {"Side A": [], "Side B": []},
            }))
            second_url = "https://www.espncricinfo.com/series/example/match/98766/example-two/full-scorecard"
            first = raw_record(
                match_id="98765", venue_id="291", venue_slug="manuka-oval-canberra",
                venue_name="Manuka Oval, Canberra",
            )
            second = raw_record(
                match_id="98766", source_url=second_url, source=second_url,
                venue_id="291", venue_slug="manuka-oval-canberra",
                venue_name="Manuka Oval, Canberra", match_date="2026-12-19",
            )
            summaries = []
            for row in (first, second):
                summaries.append({
                    "date": row["match_date"], "teams": "Side A vs Side B",
                    "score": "150/5 vs 140/8", "result": row["match_result"],
                    "venue_id": row["venue_id"], "venue_slug": row["venue_slug"],
                    "venue": row["venue_name"], "format": "T20", "gender": "male",
                    "source": row["source_url"], "source_url": row["source_url"],
                    "match_id": row["match_id"], "validation_status": "verified",
                })
            first_result = {
                "scorecard_records": [first, second], "records": [],
                "qualifying_records": [], "candidate_url_count": 2,
                "retrieved_scorecard_count": 2, "ground_stats": None,
                "status": "invalid_venue_identity",
            }
            second_result = {
                "scorecard_records": [first, second], "records": summaries,
                "qualifying_records": summaries, "candidate_url_count": 2,
                "retrieved_scorecard_count": 2, "ground_stats": None,
                "status": "incomplete_sample",
            }
            with patch.object(bridge, "discover_scorecard_urls", return_value=[URL, second_url]), patch.object(
                bridge, "collect_from_discovered_urls",
                side_effect=[first_result, second_result],
            ):
                result = bridge.run_bridge(fixture, research, root / "cache.sqlite")
            saved_fixture = json.loads(fixture.read_text())
            saved_research = json.loads(research.read_text())
            self.assertEqual(result["status"], "ok")
            self.assertEqual(saved_fixture["target_match"]["venue_id"], "291")
            self.assertEqual(saved_fixture["target_match"]["venue_slug"], "manuka-oval-canberra")
            self.assertEqual(saved_research["target_match"]["venue_id"], "291")
            self.assertEqual(saved_research["google_scorecard_import"]["venue_identity_status"], "verified")
            self.assertEqual(len(saved_research["venue_last_10_matches"]), 2)

    def test_malformed_venue_identity_is_rejected(self):
        self.assertEqual(bridge._venue_identity({"target_match": {"venue_id": "abc", "venue_slug": "Bad Slug"}})[1], "invalid_venue_identity")

    def test_fixture_mismatch_stops_before_google_discovery(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture.json"
            research = root / "research.json"
            fixture.write_text(json.dumps({"target_match": TARGET}))
            research.write_text(json.dumps({"target_match": {**TARGET, "team_1": "Different Team"}}))
            with patch.object(bridge, "discover_scorecard_urls", side_effect=AssertionError("network called")):
                result = bridge.run_bridge(fixture, research, root / "cache.sqlite")
            self.assertEqual(result["status"], "fixture_mismatch")
            self.assertFalse((root / "cache.sqlite").exists())

    def test_google_discovery_queries_both_teams_for_h2h_and_form_scorecards(self):
        queries = []
        html = f'<html><body><a href="{URL}">scorecard</a></body></html>'
        def searcher(query):
            queries.append(query)
            return html
        found = bridge.discover_scorecard_urls(
            "ENGIE Stadium, Sydney, Australia", "2026-12-27", searcher,
            ["Side A", "Side B"],
        )
        self.assertEqual(found, [URL])
        self.assertTrue(any('"Side A" "Side B"' in query for query in queries))
        self.assertTrue(any('"Side A"' in query for query in queries))
        self.assertTrue(any('"Side B"' in query for query in queries))
        self.assertTrue(any('"Side A" "ENGIE Stadium, Sydney, Australia"' in query for query in queries))
        self.assertTrue(any('"Side B" "ENGIE Stadium, Sydney, Australia"' in query for query in queries))

    def test_google_discovery_prioritizes_exact_ground_and_expands_candidate_cap(self):
        queries = []
        links = "".join(
            f'<a href="https://www.espncricinfo.com/series/s/match/{1000+i}/m/full-scorecard">scorecard</a>'
            for i in range(61)
        )
        def searcher(query):
            queries.append(query)
            return links
        found = bridge.discover_scorecard_urls(
            "The Gabba, Brisbane, Australia", "2026-12-27", searcher,
            ["Brisbane Heat", "Adelaide Strikers"],
        )
        self.assertIn('"The Gabba, Brisbane, Australia" "full scorecard" T20', queries[0])
        self.assertEqual(len(found), 60)

    def test_validated_google_scorecards_fill_h2h_and_both_team_form_panels(self):
        record = raw_record()
        record["innings"] = [
            {"team": "Side A", "total_runs": 150, "wickets": 5, "legal_balls": 120},
            {"team": "Side B", "total_runs": 140, "wickets": 8, "legal_balls": 120},
        ]
        research = {
            "h2h_last_5": [],
            "team_last_5": {"Side A": [], "Side B": []},
        }
        result = bridge._merge_google_panels(
            research, [record],
            {"team_1": "Side A", "team_2": "Side B", "date": "2026-12-27"},
        )
        self.assertEqual(result["h2h_count"], 1)
        self.assertEqual(result["team_form_counts"], {"Side A": 1, "Side B": 1})
        self.assertEqual(research["h2h_last_5"][0]["match_id"], "98765")
        self.assertEqual(research["team_last_5"]["Side A"][0]["result"], "Won")
        self.assertEqual(research["team_last_5"]["Side B"][0]["result"], "Lost")
        self.assertEqual(research["team_last_5"]["Side B"][0]["score"], "140/8 (20.0)")

    def test_google_panel_fallback_rejects_women_dls_future_and_non_t20_records(self):
        base = raw_record()
        base["innings"] = [
            {"team": "Side A", "total_runs": 150, "wickets": 5, "legal_balls": 120},
            {"team": "Side B", "total_runs": 140, "wickets": 8, "legal_balls": 120},
        ]
        rejected = [
            dict(base, match_id="women", match_gender="female"),
            dict(base, match_id="dls", dls_applied=True),
            dict(base, match_id="future", match_date="2026-12-27"),
            dict(base, match_id="odi", match_format="ODI"),
            dict(base, match_id="abandoned", match_result="Match abandoned"),
        ]
        research = {"h2h_last_5": [], "team_last_5": {"Side A": [], "Side B": []}}
        result = bridge._merge_google_panels(
            research, rejected,
            {"team_1": "Side A", "team_2": "Side B", "date": "2026-12-27"},
        )
        self.assertEqual(result["candidate_scorecards"], 0)
        self.assertEqual(result["h2h_count"], 0)
        self.assertEqual(result["team_form_counts"], {"Side A": 0, "Side B": 0})

    def test_google_venue_scorecards_fill_same_ground_rows_only_with_reconciled_audit(self):
        record = raw_record()
        record["innings"] = [
            {"team": "Side A", "total_runs": 150, "wickets": 5, "legal_balls": 120},
            {"team": "Side B", "total_runs": 140, "wickets": 8, "legal_balls": 120},
        ]
        research = {
            "same_ground_last_5": {
                "coverage_complete": True,
                "coverage_source_url": "https://www.espncricinfo.com/records/ground/team-match-results/engie-stadium-sydney",
                "coverage_by_team": {"Side A": 1, "Side B": 1},
                "by_team": {"Side A": [], "Side B": []},
            }
        }
        result = bridge._merge_google_same_ground(
            research, [record],
            {"team_1": "Side A", "team_2": "Side B"},
            IDENTITY,
        )
        self.assertTrue(result["verified"])
        self.assertEqual(result["coverage_by_team"], {"Side A": 1, "Side B": 1})
        self.assertEqual(research["same_ground_last_5"]["by_team"]["Side A"][0]["opponent"], "Side B")

    def test_statz_canonical_ground_index_can_audit_espn_venue_identity(self):
        record = raw_record(
            venue_id="291", venue_slug="manuka-oval-canberra",
            venue_name="Manuka Oval, Canberra",
        )
        research = {
            "same_ground_last_5": {
                "coverage_complete": True,
                "coverage_source_url": "https://statz.ai/cricket/grounds/manuka-oval/t20",
                "coverage_by_team": {"Side A": 1, "Side B": 1},
                "by_team": {"Side A": [], "Side B": []},
            }
        }
        result = bridge._merge_google_same_ground(
            research, [record],
            {"team_1": "Side A", "team_2": "Side B",
             "venue": "Corroboree Group Manuka Oval, Canberra"},
            {"venue_id": "291", "venue_slug": "manuka-oval-canberra"},
        )
        self.assertTrue(result["verified"])
        self.assertEqual(result["coverage_by_team"], {"Side A": 1, "Side B": 1})

    def test_google_search_results_cannot_claim_exhaustive_same_ground_coverage(self):
        record = raw_record()
        record["innings"] = [
            {"team": "Side A", "total_runs": 150, "wickets": 5, "legal_balls": 120},
            {"team": "Side B", "total_runs": 140, "wickets": 8, "legal_balls": 120},
        ]
        research = {
            "same_ground_last_5": {
                "coverage_complete": True,
                "coverage_source_url": "https://www.espncricinfo.com/records/ground/team-match-results/engie-stadium-sydney",
                "coverage_by_team": {"Side A": 2, "Side B": 1},
                "by_team": {"Side A": [], "Side B": []},
            }
        }
        result = bridge._merge_google_same_ground(
            research, [record],
            {"team_1": "Side A", "team_2": "Side B"},
            {"venue_slug": "engie-stadium-sydney"},
        )
        self.assertFalse(result["verified"])
        self.assertFalse(research["same_ground_last_5"]["verified"])

    def test_import_gate_requires_exact_identity_mens_t20_completed_before_target(self):
        candidates = [
            raw_record(),
            raw_record(match_id="wrong-ground", venue_id="999"),
            raw_record(match_id="women", match_gender="female"),
            raw_record(match_id="odi", match_format="ODI"),
            raw_record(match_id="future", match_date="2026-12-27"),
            raw_record(match_id="dls", dls_applied=True),
            raw_record(match_id="abandoned", match_result="Match abandoned"),
            raw_record(match_id="unverified", validation_status="rejected"),
        ]
        accepted = bridge._importable_records(candidates, IDENTITY, "2026-12-27")
        self.assertEqual([row["match_id"] for row in accepted], ["98765"])

    def test_missing_identifier_is_counted_and_preserved_separately(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture.json"
            research = root / "research.json"
            fixture.write_text(json.dumps({"target_match": TARGET}))
            research.write_text(json.dumps({"target_match": {k: TARGET.get(k, "") for k in ("team_1", "team_2", "date", "venue", "format")}, "venue_last_10_matches": []}))
            incomplete = raw_record()
            incomplete.pop("source_url")
            incomplete.pop("source")
            collected = {
                "scorecard_records": [raw_record(), incomplete],
                "records": [{
                    "date": "2026-12-20", "teams": "Side A vs Side B", "score": "150/5 vs 140/8",
                    "result": "Side A won by 10 runs", "venue_id": IDENTITY["venue_id"],
                    "venue_slug": IDENTITY["venue_slug"], "venue": "ENGIE Stadium",
                    "format": "T20", "gender": "male", "source": URL,
                    "source_url": URL, "match_id": "98765", "validation_status": "verified",
                }],
                "candidate_url_count": 1, "retrieved_scorecard_count": 2,
                "ground_stats": None,
            }
            with patch.object(bridge, "discover_scorecard_urls", return_value=[URL]), patch.object(
                bridge, "collect_from_discovered_urls", return_value=collected
            ):
                result = bridge.run_bridge(fixture, research, root / "cache.sqlite")
            saved = json.loads(research.read_text())
            self.assertEqual(result["status"], "imported_partial_canonical")
            self.assertEqual(saved["google_scorecard_import"]["accepted_missing_id_count"], 1)
            self.assertEqual(saved["google_scorecard_import"]["missing_venue_row_count"], 1)
            self.assertEqual(len(saved["venue_last_10_matches"]), 1)
            self.assertIn(incomplete, saved["google_scorecard_records_missing_identifiers"])

    def test_synthetic_end_to_end_import_merges_validated_scorecard(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture.json"
            research = root / "research.json"
            fixture.write_text(json.dumps({"target_match": TARGET}))
            original = {
                "target_match": {k: TARGET.get(k, "") for k in ("team_1", "team_2", "date", "venue", "format")},
                "operator_note": "preserve me",
                "venue_last_10_matches": [],
            }
            research.write_text(json.dumps(original))
            record = raw_record()
            summary = {
                "date": record["match_date"], "teams": "Side A vs Side B",
                "score": "150/5 vs 140/8", "result": record["match_result"],
                "venue_id": IDENTITY["venue_id"], "venue_slug": IDENTITY["venue_slug"],
                "venue": "ENGIE Stadium", "format": "T20", "gender": "male",
                "source": URL, "source_url": URL, "match_id": "98765",
                "validation_status": "verified",
            }
            collected = {
                "scorecard_records": [record], "records": [summary],
                "qualifying_records": [summary], "candidate_url_count": 1,
                "retrieved_scorecard_count": 1, "ground_stats": None,
            }
            with patch.object(bridge, "discover_scorecard_urls", return_value=[URL]), patch.object(
                bridge, "collect_from_discovered_urls", return_value=collected
            ):
                result = bridge.run_bridge(fixture, research, root / "cache.sqlite")
            saved = json.loads(research.read_text())
            self.assertEqual(result["status"], "ok")
            self.assertTrue(saved["google_scorecard_import"]["canonical_import_complete"])
            self.assertEqual(saved["operator_note"], "preserve me")
            self.assertEqual(saved["google_discovered_scorecard_urls"], [URL])
            self.assertEqual(saved["google_scorecard_records"][0]["match_id"], "98765")
            self.assertEqual(saved["venue_last_10_matches"][0]["match_id"], "98765")

    def test_empty_google_gap_fill_preserves_verified_primary_venue_scorecards(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture.json"
            research = root / "research.json"
            fixture.write_text(json.dumps({"target_match": TARGET}))
            primary_rows = []
            for index in range(10):
                day = index + 1
                primary_rows.append({
                    "date": f"2026-12-{day:02d}",
                    "teams": "Side A vs Side B",
                    "score": "150/5 (20.0) vs 140/8 (20.0)",
                    "result": "Side A won by 10 runs",
                    "venue": "ENGIE Stadium, Sydney",
                    "format": "T20",
                    "gender": "male",
                    "source": "https://cricsheet.org/downloads/all_json.zip",
                    "match_id": f"primary-{index}",
                })
            unverified_google_row = {
                "date": "2026-12-11", "teams": "Side A vs Side B",
                "score": "155/4 (20.0) vs 140/8 (20.0)",
                "result": "Side A won by 15 runs", "venue": "ENGIE Stadium, Sydney",
                "format": "T20", "gender": "male", "source": URL,
                "source_url": URL, "match_id": "unverified-google-row",
            }
            original = {
                "target_match": TARGET,
                "venue_last_10_matches": primary_rows + [unverified_google_row],
            }
            research.write_text(json.dumps(original))
            empty = {
                "scorecard_records": [], "records": [], "qualifying_records": [],
                "candidate_url_count": 0, "retrieved_scorecard_count": 0,
                "ground_stats": None,
            }
            with patch.object(bridge, "discover_scorecard_urls", return_value=[]), patch.object(
                bridge, "collect_from_discovered_urls", return_value=empty
            ):
                result = bridge.run_bridge(fixture, research, root / "cache.sqlite")
            saved = json.loads(research.read_text())
            self.assertEqual(result["status"], "no_validated_matches")
            self.assertEqual(len(saved["venue_last_10_matches"]), 10)
            self.assertTrue(all(not row.get("google_discovered") for row in saved["venue_last_10_matches"]))

    def test_atomic_replace_failure_preserves_original_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "research.json"
            original = '{"keep": true}\n'
            path.write_text(original)
            with patch.object(bridge.os, "replace", side_effect=OSError("simulated replace failure")):
                with self.assertRaises(OSError):
                    bridge._atomic_write_json(path, {"new": True})
            self.assertEqual(path.read_text(), original)
            self.assertEqual(list(Path(directory).glob(".research.json.*.tmp")), [])

    def test_second_collector_run_reuses_same_sqlite_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = ScorecardCache(Path(directory) / "cache.sqlite")
            fetched = []
            record = raw_record()
            def fetcher(url):
                fetched.append(url)
                return "synthetic scorecard html"
            def persist(cache_obj, body, url, validation_result=None):
                cache_obj.put(url, body, permanent=True, match_status="verified")
            with patch.object(collector, "validate_espncricinfo_html", return_value=record), patch.object(
                collector, "cache_finalized_scorecard", side_effect=persist
            ):
                first = collector.collect_from_discovered_urls(
                    [URL], venue_id=IDENTITY["venue_id"], venue_slug=IDENTITY["venue_slug"],
                    target_date="2026-12-27", cache=cache, fetcher=fetcher,
                )
                second = collector.collect_from_discovered_urls(
                    [URL], venue_id=IDENTITY["venue_id"], venue_slug=IDENTITY["venue_slug"],
                    target_date="2026-12-27", cache=cache, fetcher=fetcher,
                )
            self.assertEqual(len(fetched), 1)
            self.assertEqual(first["retrieved_scorecard_count"], 1)
            self.assertEqual(second["retrieved_scorecard_count"], 1)
            self.assertEqual(second["scorecard_records"][0]["match_id"], "98765")


if __name__ == "__main__":
    unittest.main()

