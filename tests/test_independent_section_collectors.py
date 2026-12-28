import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import run_section_collectors as runner


class IndependentSectionCollectorTests(unittest.TestCase):
    def test_google_gap_fill_is_last_after_primary_collectors(self):
        self.assertTrue(runner.PRIMARY_COLLECTORS)
        self.assertEqual(runner.GOOGLE_GAP_FILL[-1][1], "google_it_bridge.py")
        self.assertTrue(all(item not in runner.PRIMARY_COLLECTORS for item in runner.GOOGLE_GAP_FILL))
        for _, script, _ in runner.PRIMARY_COLLECTORS + runner.GOOGLE_GAP_FILL:
            self.assertTrue((runner.ROOT / "scripts" / script).is_file(), script)

    def test_independent_plan_includes_required_section_sources(self):
        scripts = {script for _, script, _ in runner.PRIMARY_COLLECTORS}
        self.assertIn("fetch_h2h_cricsheet.py", scripts)
        self.assertIn("fetch_team_last_5_cricsheet.py", scripts)
        self.assertIn("fetch_fenstats_venue.py", scripts)
        self.assertIn("fetch_cricsheet_histories.py", scripts)
        self.assertIn("fetch_cricbuzz_player_histories.py", scripts)

    @patch("scripts.run_section_collectors.time.monotonic", return_value=0)
    @patch("scripts.run_section_collectors.subprocess.run")
    def test_opencricket_history_collection_covers_full_published_squads(self, run, _clock):
        run.return_value = type("Result", (), {"returncode": 0})()
        runner.run_collectors()
        opencricket_call = next(
            call for call in run.call_args_list
            if Path(call.args[0][-1]).name == "fetch_opencricket_profiles.py"
        )
        self.assertEqual(opencricket_call.kwargs["env"]["OPENCRICKET_MAX_PLAYERS"], "44")

    @patch("scripts.run_section_collectors.time.monotonic", return_value=0)
    @patch("scripts.run_section_collectors.subprocess.run")
    def test_failure_of_one_collector_does_not_stop_later_collectors(self, run, _clock):
        run.side_effect = [type("Result", (), {"returncode": 1})()] + [
            type("Result", (), {"returncode": 0})()
            for _ in range(len(runner.PRIMARY_COLLECTORS) + len(runner.GOOGLE_GAP_FILL) - 1)
        ]
        self.assertEqual(runner.run_collectors(), 0)
        self.assertEqual(run.call_count, len(runner.PRIMARY_COLLECTORS) + len(runner.GOOGLE_GAP_FILL))

    @patch("scripts.run_section_collectors.time.monotonic", return_value=0)
    @patch("scripts.run_section_collectors.subprocess.run")
    def test_google_runs_after_all_primary_collectors(self, run, _clock):
        run.return_value = type("Result", (), {"returncode": 0})()
        runner.run_collectors()
        final_call = run.call_args_list[-1]
        self.assertEqual(Path(final_call.args[0][-1]).name, "google_it_bridge.py")


if __name__ == "__main__":
    unittest.main()
