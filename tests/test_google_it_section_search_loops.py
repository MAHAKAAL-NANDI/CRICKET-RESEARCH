import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from scripts.google_it.section_search_loops import SECTION_KEYS, run_section_search_loops

class GoogleItSectionSearchLoopTests(unittest.TestCase):
    def test_each_section_has_separate_persisted_search_ledger(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "fixture.json"
            research = Path(temp) / "research.json"
            fixture.write_text(json.dumps({"target_match":{
                "team_1":"Sydney Thunder","team_2":"Melbourne Renegades",
                "venue":"Sydney Showground Stadium","date":"2026-12-29"
            }}), encoding="utf-8")
            research.write_text("{}", encoding="utf-8")
            queries = []
            def searcher(url):
                queries.append(parse_qs(urlsplit(url).query).get("q", [""])[0])
                return '<html><a href="https://www.espncricinfo.com/series/example/full-scorecard">Scorecard</a></html>'
            first = run_section_search_loops(fixture, research, searcher=searcher, max_rounds_per_section=2)
            stored = json.loads(research.read_text(encoding="utf-8"))
            ledger = stored["google_it_section_search_ledger"]
            self.assertEqual(set(ledger), set(SECTION_KEYS))
            self.assertEqual(first["status"], "search_rounds_completed")
            self.assertTrue(all(ledger[key]["candidate_urls"] for key in SECTION_KEYS))
            self.assertTrue(all(ledger[key]["rounds"] == 2 for key in SECTION_KEYS))
            first_query_count = len(queries)
            run_section_search_loops(fixture, research, searcher=searcher, max_rounds_per_section=1)
            stored_again = json.loads(research.read_text(encoding="utf-8"))
            self.assertGreater(len(queries), first_query_count)
            self.assertTrue(all(stored_again["google_it_section_search_ledger"][key]["rounds"] == 3 for key in SECTION_KEYS))
            self.assertTrue(all(stored_again["google_it_section_search_ledger"][key]["status"] == "incomplete_searching" for key in SECTION_KEYS))

    def test_section_plan_has_distinct_queries_for_each_report_area(self):
        from scripts.google_it.section_search_loops import _base_queries
        target = {"team_1":"Team Alpha","team_2":"Team Beta","venue":"Ground Z","date":"2026-12-29"}
        plans = _base_queries(target)
        self.assertEqual(set(plans), set(SECTION_KEYS))
        self.assertNotEqual(plans["h2h_last_5"], plans["venue_last_10"])
        self.assertNotEqual(plans["team_a_form_last_5"], plans["team_b_form_last_5"])

if __name__ == "__main__":
    unittest.main()
