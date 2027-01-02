import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import run_section_collectors as runner


class IndependentSectionCollectorTests(unittest.TestCase):
    def test_google_gap_fill_precedes_optional_statsguru_fallback(self):
        self.assertTrue(runner.PRIMARY_COLLECTORS)
        self.assertEqual(runner.GOOGLE_GAP_FILL[0][1], "google_it_bridge.py")
        self.assertEqual(runner.GOOGLE_GAP_FILL[-1][1], "fetch_google_player_histories.py")
        self.assertNotIn("fetch_google_discovered_venue.py",
                         [item[1] for item in runner.GOOGLE_GAP_FILL])
        self.assertTrue(all(item not in runner.PRIMARY_COLLECTORS for item in runner.GOOGLE_GAP_FILL))
        statsguru = [item for item in runner.OPTIONAL_FALLBACK_COLLECTORS
                     if item[1] == "fetch_espncricinfo_statsguru_direct.py"]
        self.assertEqual(len(statsguru), 1)
        self.assertNotIn(statsguru[0], runner.PRIMARY_COLLECTORS)
        self.assertNotIn(statsguru[0], runner.GOOGLE_GAP_FILL)
        self.assertEqual(runner.GOOGLE_DOMAIN_RESEARCH[0][1], "google_domain_research.py")
        for _, script, _ in (runner.PRIMARY_COLLECTORS + runner.GOOGLE_GAP_FILL
                             + runner.GOOGLE_DOMAIN_RESEARCH + runner.SHORT_CAREER_AUDITS
                             + runner.OPTIONAL_FALLBACK_COLLECTORS):
            self.assertTrue((runner.ROOT / "scripts" / script).is_file(), script)

    def test_match_level_report_sections_run_before_long_player_history_sources(self):
        scripts = [item[1] for item in runner.PRIMARY_COLLECTORS]
        panel_sources = [
            "fetch_team_last_5_cricsheet.py",
            "fetch_h2h_cricsheet.py",
            "fetch_opencricket_research.py",
            "fetch_fenstats_venue.py",
            "fetch_official_league_sources.py",
        ]
        player_sources = [
            "fetch_cricsheet_histories.py",
            "fetch_nzc_archive_player_histories.py",
            "fetch_northern_territory_top_end_histories.py",
            "fetch_cricbuzz_player_histories.py",
            "fetch_espn_player_histories.py",
            "fetch_opencricket_profiles.py",
            "fetch_cricket_australia_histories.py",
            "fetch_pcb_top_end_histories.py",
            "fetch_pavilion_t20_max_histories.py",
            "fetch_bigballsdata_histories.py",
        ]
        self.assertEqual(scripts[:len(panel_sources)], panel_sources)
        self.assertEqual(scripts[len(panel_sources):], player_sources)
        self.assertEqual(runner.GOOGLE_GAP_FILL[0][1], "google_it_bridge.py")

    def test_primary_collectors_reserve_google_and_short_career_audit_budgets(self):
        google_budget = sum(cap for _, _, cap in runner.GOOGLE_GAP_FILL)
        audit_budget = sum(cap for _, _, cap in runner.SHORT_CAREER_AUDITS)
        domain_budget = sum(cap for _, _, cap in runner.GOOGLE_DOMAIN_RESEARCH)
        self.assertEqual(runner.GOOGLE_RESERVE_SECONDS, google_budget + domain_budget + audit_budget)
        self.assertGreaterEqual(google_budget, 600)
        self.assertGreaterEqual(audit_budget, 180)

    def test_workflow_step_timeouts_allow_the_full_collector_budget(self):
        import re
        workflows = [
            runner.ROOT / ".github" / "workflows" / "build-report.yml",
            runner.ROOT / ".github" / "workflows" / "research-only.yml",
        ]
        for workflow in workflows:
            text = workflow.read_text(encoding="utf-8")
            match = re.search(
                r"Run independent section collectors[^\n]*\n(?:[^\n]*\n){0,3}\s+timeout-minutes:\s*(\d+)",
                text,
            )
            self.assertIsNotNone(match, str(workflow))
            self.assertGreaterEqual(int(match.group(1)) * 60, runner.TOTAL_BUDGET_SECONDS + 300)

    def test_cricket_australia_history_collector_has_a_full_squad_runtime_budget(self):
        entry = next(
            item for item in runner.PRIMARY_COLLECTORS
            if item[1] == "fetch_cricket_australia_histories.py"
        )
        self.assertGreaterEqual(entry[2], 600)

    def test_cricbuzz_history_collector_has_time_for_all_incomplete_squad_players(self):
        entry = next(
            item for item in runner.PRIMARY_COLLECTORS
            if item[1] == "fetch_cricbuzz_player_histories.py"
        )
        self.assertGreaterEqual(entry[2], 420)

    def test_independent_plan_includes_required_section_sources(self):
        scripts = {script for _, script, _ in runner.PRIMARY_COLLECTORS}
        self.assertIn("fetch_h2h_cricsheet.py", scripts)
        self.assertIn("fetch_team_last_5_cricsheet.py", scripts)
        self.assertIn("fetch_fenstats_venue.py", scripts)
        self.assertIn("fetch_cricsheet_histories.py", scripts)
        self.assertIn("fetch_nzc_archive_player_histories.py", scripts)
        self.assertIn("fetch_cricbuzz_player_histories.py", scripts)
        self.assertNotIn("fetch_espncricinfo_statsguru_direct.py", scripts)

    @patch("scripts.run_section_collectors._report_is_ready", return_value=False)
    @patch("scripts.run_section_collectors.time.monotonic", return_value=0)
    @patch("scripts.run_section_collectors.subprocess.run")
    def test_failure_of_one_collector_does_not_stop_later_collectors(self, run, _clock, _readiness):
        total = (len(runner.PRIMARY_COLLECTORS) + len(runner.GOOGLE_GAP_FILL)
                 + len(runner.GOOGLE_DOMAIN_RESEARCH) + len(runner.SHORT_CAREER_AUDITS)
                 + len(runner.OPTIONAL_FALLBACK_COLLECTORS))
        run.side_effect = [type("Result", (), {"returncode": 1})()] + [
            type("Result", (), {"returncode": 0})() for _ in range(total - 1)
        ]
        self.assertEqual(runner.run_collectors(), 0)
        self.assertEqual(run.call_count, total)

    @patch("scripts.run_section_collectors._report_is_ready", return_value=False)
    @patch("scripts.run_section_collectors.time.monotonic", return_value=0)
    @patch("scripts.run_section_collectors.subprocess.run")
    def test_google_runs_after_primary_collectors_and_before_statsguru(self, run, _clock, _readiness):
        run.return_value = type("Result", (), {"returncode": 0})()
        runner.run_collectors()
        called = [Path(call.args[0][-1]).name for call in run.call_args_list]
        primary_count = len(runner.PRIMARY_COLLECTORS)
        google_count = len(runner.GOOGLE_GAP_FILL)
        audit_count = len(runner.SHORT_CAREER_AUDITS)
        optional_count = len(runner.OPTIONAL_FALLBACK_COLLECTORS)
        self.assertEqual(called[:primary_count],
                         [item[1] for item in runner.PRIMARY_COLLECTORS])
        self.assertEqual(called[primary_count:primary_count + google_count],
                         [item[1] for item in runner.GOOGLE_GAP_FILL])
        domain_start = primary_count + google_count
        self.assertEqual(called[domain_start:domain_start + len(runner.GOOGLE_DOMAIN_RESEARCH)],
                         [item[1] for item in runner.GOOGLE_DOMAIN_RESEARCH])
        audit_start = domain_start + len(runner.GOOGLE_DOMAIN_RESEARCH)
        self.assertEqual(called[audit_start:audit_start + audit_count],
                         [item[1] for item in runner.SHORT_CAREER_AUDITS])
        self.assertEqual(called[-optional_count:],
                         [item[1] for item in runner.OPTIONAL_FALLBACK_COLLECTORS])
        self.assertLess(called.index("fetch_google_player_histories.py"),
                        called.index("fetch_espncricinfo_statsguru_direct.py"))
        self.assertLess(called.index("google_it_bridge.py"),
                        called.index("fetch_espncricinfo_statsguru_direct.py"))


if __name__ == "__main__":
    unittest.main()
