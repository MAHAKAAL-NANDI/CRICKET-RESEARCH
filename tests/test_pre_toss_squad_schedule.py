from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class OfficialXIWatcherScheduleTests(unittest.TestCase):
    def test_watcher_runs_every_five_minutes_and_activates_one_hour_before_kickoff(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "*/5 * * * *"', workflow)
        self.assertIn("watch_start=kickoff-timedelta(hours=1)", workflow)
        self.assertIn("active=watch_start <= now", workflow)
        self.assertIn("poll_official_xi.py --timeout-seconds 0", workflow)
        self.assertNotIn("--interval-seconds", workflow)
        self.assertNotIn("--timeout-seconds 240", workflow)

    def test_xi_watcher_does_not_start_or_dispatch_google_it_research(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertNotIn("research-only.yml", workflow)
        self.assertNotIn("pre_match", workflow)
        self.assertNotIn("Dispatch complete squad preview", workflow)

    def test_final_report_setup_is_dispatched_only_after_verified_xi(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        dispatch = workflow.split("      - name: Dispatch final XI report build for this fixture", 1)[1]
        self.assertIn("steps.verify.outputs.confirmed == 'true'", dispatch)
        self.assertIn("steps.persist.outputs.dispatch == 'true'", dispatch)
        self.assertIn("gh workflow run build-report.yml", dispatch)
        self.assertIn("dry_run=false", dispatch)
        self.assertIn("-f handoff_package=true", dispatch)

    def test_watch_activation_is_one_hour_before_kickoff_with_timezone_conversion(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn('if time_text.endswith(" IST"):', workflow)
        self.assertIn('elif time_text.endswith(" UTC"):', workflow)
        self.assertIn('explicit_tz=ZoneInfo("UTC")', workflow)
        self.assertIn('.astimezone(ZoneInfo("Asia/Kolkata"))', workflow)


if __name__ == "__main__":
    unittest.main()
