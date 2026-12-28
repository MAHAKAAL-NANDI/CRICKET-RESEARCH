import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import run_section_collectors as runner


class FakeProcess:
    def __init__(self, returncode=0):
        self.pid = 12345
        self.returncode = returncode
        self.wait_calls = []

    def wait(self, timeout=None):
        self.wait_calls.append(timeout)
        return self.returncode


class IndependentSectionCollectorTests(unittest.TestCase):
    def test_google_gap_fill_precedes_optional_statsguru_fallback(self):
        self.assertTrue(runner.PRIMARY_COLLECTORS)
        self.assertEqual(runner.GOOGLE_GAP_FILL[0][1], "fetch_google_discovered_venue.py")
        self.assertIn("fetch_google_player_histories.py", [item[1] for item in runner.GOOGLE_GAP_FILL])
        self.assertEqual(runner.GOOGLE_GAP_FILL[-1][1], "google_it_bridge.py")
        self.assertIn("fetch_google_discovered_venue.py",
                      [item[1] for item in runner.GOOGLE_GAP_FILL])
        self.assertTrue(all(item not in runner.PRIMARY_COLLECTORS for item in runner.GOOGLE_GAP_FILL))
        statsguru = [item for item in runner.OPTIONAL_FALLBACK_COLLECTORS
                     if item[1] == "fetch_espncricinfo_statsguru_direct.py"]
        self.assertEqual(len(statsguru), 1)
        self.assertNotIn(statsguru[0], runner.PRIMARY_COLLECTORS)
        self.assertNotIn(statsguru[0], runner.GOOGLE_GAP_FILL)
        for _, script, _ in (runner.PRIMARY_COLLECTORS + runner.GOOGLE_GAP_FILL
                             + runner.OPTIONAL_FALLBACK_COLLECTORS):
            self.assertTrue((runner.ROOT / "scripts" / script).is_file(), script)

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
        self.assertIn("fetch_cricbuzz_player_histories.py", scripts)
        self.assertNotIn("fetch_espncricinfo_statsguru_direct.py", scripts)

    @patch("scripts.run_section_collectors._google_sections_complete", return_value=True)
    @patch("scripts.run_section_collectors.time.monotonic", return_value=0)
    @patch("scripts.run_section_collectors.subprocess.Popen")
    def test_failure_of_one_collector_does_not_stop_later_collectors(self, popen, _clock, _complete):
        total = (len(runner.PRIMARY_COLLECTORS) + len(runner.GOOGLE_GAP_FILL)
                 + len(runner.OPTIONAL_FALLBACK_COLLECTORS))
        popen.side_effect = [FakeProcess(returncode=1)] + [
            FakeProcess(returncode=0) for _ in range(total - 1)
        ]
        self.assertEqual(runner.run_collectors(), 0)
        self.assertEqual(popen.call_count, total)
        self.assertTrue(all(call.kwargs.get("start_new_session") is True
                            for call in popen.call_args_list))

    @patch("scripts.run_section_collectors._google_sections_complete", return_value=True)
    @patch("scripts.run_section_collectors.time.monotonic", return_value=0)
    @patch("scripts.run_section_collectors.subprocess.Popen")
    def test_google_runs_after_primary_collectors_and_before_statsguru(self, popen, _clock, _complete):
        popen.return_value = FakeProcess(returncode=0)
        runner.run_collectors()
        called = [Path(call.args[0][-1]).name for call in popen.call_args_list]
        primary_count = len(runner.PRIMARY_COLLECTORS)
        google_count = len(runner.GOOGLE_GAP_FILL)
        optional_count = len(runner.OPTIONAL_FALLBACK_COLLECTORS)
        self.assertEqual(called[:primary_count],
                         [item[1] for item in runner.PRIMARY_COLLECTORS])
        self.assertEqual(called[primary_count:primary_count + google_count],
                         [item[1] for item in runner.GOOGLE_GAP_FILL])
        self.assertEqual(called[-optional_count:],
                         [item[1] for item in runner.OPTIONAL_FALLBACK_COLLECTORS])
        self.assertLess(called.index("fetch_google_player_histories.py"),
                        called.index("fetch_espncricinfo_statsguru_direct.py"))
        self.assertLess(called.index("google_it_bridge.py"),
                        called.index("fetch_espncricinfo_statsguru_direct.py"))


    @patch("scripts.run_section_collectors._google_sections_complete", side_effect=[False, True])
    @patch("scripts.run_section_collectors.time.monotonic", return_value=0)
    @patch("scripts.run_section_collectors.subprocess.Popen")
    def test_google_repeats_all_independent_searches_until_sections_validate(
            self, popen, _clock, complete):
        popen.return_value = FakeProcess(returncode=0)
        self.assertEqual(runner.run_collectors(), 0)
        called = [Path(call.args[0][-1]).name for call in popen.call_args_list]
        primary = [item[1] for item in runner.PRIMARY_COLLECTORS]
        google = [item[1] for item in runner.GOOGLE_GAP_FILL]
        self.assertEqual(called[:len(primary)], primary)
        self.assertEqual(called[len(primary):len(primary) + len(google)], google)
        self.assertEqual(called[len(primary) + len(google):len(primary) + 2 * len(google)], google)
        self.assertEqual(complete.call_count, 2)

    @patch("scripts.run_section_collectors.os.killpg")
    @patch("scripts.run_section_collectors.time.monotonic", side_effect=[0, 0, 2])
    @patch("scripts.run_section_collectors.subprocess.Popen")
    def test_timed_out_collector_process_group_is_terminated(self, popen, _clock, killpg):
        process = FakeProcess()
        popen.return_value = process
        failures = []
        runner._run_group(
            [("slow collector", "slow.py", 1)],
            deadline=1,
            failures=failures,
        )
        killpg.assert_called_once()
        self.assertEqual(failures[0][2], "timeout; process group terminated")


if __name__ == "__main__":
    unittest.main()
