import unittest
from unittest.mock import patch
from pathlib import Path
from scripts import verify_official_board_xi as legacy
from scripts import verify_google_search_xi as google_xi
from scripts.xi_validation import valid_source_url

class GoogleOnlyOfficialXITests(unittest.TestCase):
    def test_legacy_external_page_verifier_is_disabled(self):
        self.assertEqual(legacy.main(),2)

    def test_only_google_search_urls_are_valid_xi_provenance(self):
        self.assertTrue(valid_source_url("https://www.google.com/search?q=playing+XI"))
        self.assertFalse(valid_source_url("https://www.icc-cricket.com/matches/example"))
        self.assertFalse(valid_source_url("https://www.cricbuzz.com/match/example"))

    def test_google_result_parser_keeps_result_link_as_metadata_only(self):
        html='<div class="MjjYud"><a href="https://www.icc-cricket.com/match/123"><h3>India vs Sri Lanka Playing XI</h3></a><div>India Sri Lanka Playing XI</div></div>'
        parser=google_xi.SearchResults()
        parser.feed(html)
        self.assertEqual(len(parser.results),1)
        self.assertIn("Playing XI",parser.results[0]["text"])
        self.assertEqual(parser.results[0]["links"],["https://www.icc-cricket.com/match/123"])
        self.assertEqual(google_xi.official_result(parser.results[0]),"https://www.icc-cricket.com/match/123")

    def test_google_search_request_targets_google_not_result_url(self):
        class Response:
            status=200
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self): return b'<html><div class="MjjYud"><a href="https://www.icc-cricket.com/match/1"><h3>Playing XI</h3></a></div></html>'
        seen=[]
        def fake(request,timeout):
            seen.append(request.full_url)
            return Response()
        with patch.object(google_xi.urllib.request,"urlopen",side_effect=fake):
            google_xi.google_search('"Team A" "Team B" playing XI')
        self.assertEqual(len(seen),1)
        self.assertTrue(seen[0].startswith("https://www.google.com/search?"))
        self.assertNotIn("icc-cricket.com",seen[0])

    def test_xi_timestamp_requires_explicit_announcement_wording(self):
        self.assertTrue(google_xi.timestamp_from_text("Playing XI announced at 2026-12-28 18:30 IST"))
        self.assertEqual(google_xi.timestamp_from_text("Page updated 2026-12-28 18:30 IST"),"")

    def test_legacy_verifier_contains_no_direct_external_fetch(self):
        source=(Path(__file__).resolve().parents[1]/"scripts"/"verify_official_board_xi.py").read_text(encoding="utf-8")
        self.assertNotIn("urlopen",source)
        self.assertNotIn("urllib.request",source)

if __name__=="__main__":
    unittest.main()
