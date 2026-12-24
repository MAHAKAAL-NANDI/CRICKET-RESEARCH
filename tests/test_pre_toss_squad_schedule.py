from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PreTossSquadScheduleTests(unittest.TestCase):
    def test_official_xi_watcher_schedules_pre_toss_preview(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "*/5 * * * *"', workflow)
        self.assertIn('pre_match: ${{ steps.window.outputs.pre_match }}', workflow)
        self.assertIn('pre_match=now < kickoff and now.minute % 15 == 0', workflow)
        self.assertIn('active=now <= kickoff+timedelta(hours=5)', workflow)
        preview = workflow.split("  preview:", 1)[1].split("  deliver:", 1)[0]
        self.assertIn("needs.poll.outputs.pre_match == 'true'", preview)
        self.assertIn("needs.poll.outputs.confirmed != 'true'", preview)
        self.assertIn("uses: ./.github/workflows/build-report.yml", preview)

    def test_final_xi_delivery_remains_separate_and_requires_verified_xi(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        deliver = workflow.split("  deliver:", 1)[1]
        self.assertIn("needs.poll.outputs.confirmed == 'true'", deliver)
        self.assertIn("uses: ./.github/workflows/build-report.yml", deliver)


if __name__ == "__main__":
    unittest.main()
