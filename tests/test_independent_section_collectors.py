import unittest
from unittest.mock import patch
from scripts import run_section_collectors as runner
from scripts import google_search_only as google


class GoogleOnlyResearchTests(unittest.TestCase):
    def test_runner_has_exactly_one_google_search_collector(self):
        self.assertTrue(runner.GOOGLE_COLLECTOR.is_file())
        self.assertNotIn("fetch_cricsheet_histories.py", runner.__dict__.values())
        self.assertEqual(runner.GOOGLE_COLLECTOR.name, "google_search_only.py")

    def test_query_plan_researches_each_report_panel_independently(self):
        data={
          "target_match":{"team_1":"Team A","team_2":"Team B","venue":"Ground X","date":"2026-12-28"},
          "teams":[{"name":"Team A","players":[{"name":"Player A"}]},
                   {"name":"Team B","players":[{"name":"Player B"}]}]
        }
        plan=google.query_plan(data)
        for key in ("fixture","h2h_last_5","venue_last_10","ground_stats",
                    "team_last_5_1","team_last_5_2","same_ground_last_5_1",
                    "same_ground_last_5_2","official_xi","player:Team A:Player A","player:Team B:Player B"):
            self.assertIn(key,plan)
            self.assertTrue(plan[key])

    def test_google_result_urls_are_not_requested_by_the_collector(self):
        import inspect
        source=inspect.getsource(google.google_search)
        self.assertEqual(google.GOOGLE,"https://www.google.com/search?")
        self.assertIn("urllib.request.urlopen",source)
        self.assertIn("GOOGLE+",source)
        self.assertNotIn("result_url",source)

    def test_google_html_parser_extracts_search_result_snippets(self):
        html='<div class="MjjYud"><a href="https://www.icc-cricket.com/match/1"><h3>Team A vs Team B scorecard</h3></a><div>Team A vs Team B full scorecard</div></div>'
        parser=google.Results()
        parser.feed(html)
        self.assertEqual(len(parser.items),1)
        self.assertIn("scorecard",parser.items[0]["title"].casefold())
        self.assertIn("scorecard",parser.items[0]["snippet"].casefold())
        self.assertEqual(parser.items[0]["url"],"https://www.icc-cricket.com/match/1")

    def test_google_basic_html_fallback_extracts_redirected_result_links(self):
        html='<a href="/url?q=https%3A%2F%2Fwww.icc-cricket.com%2Fmatch%2F2"><h3>Official Team A scorecard</h3></a><div>Team A innings and full scorecard</div>'
        parser=google.FallbackResults()
        parser.feed(html)
        self.assertEqual(len(parser.items),1)
        self.assertEqual(parser.items[0]["url"],"https://www.icc-cricket.com/match/2")
        self.assertIn("scorecard",parser.items[0]["snippet"].casefold())

    @patch("scripts.run_section_collectors.subprocess.run")
    def test_runner_invokes_only_google_search_script(self, run):
        run.return_value.returncode=0
        self.assertEqual(runner.run_collectors(),0)
        args=run.call_args.args[0]
        self.assertEqual(args[-1],str(runner.GOOGLE_COLLECTOR))
        self.assertEqual(run.call_count,1)

    @patch("scripts.run_section_collectors.subprocess.run")
    def test_google_failure_does_not_fall_back_to_other_providers(self, run):
        run.return_value.returncode=3
        self.assertEqual(runner.run_collectors(),3)
        self.assertEqual(run.call_count,1)


if __name__=="__main__":
    unittest.main()
