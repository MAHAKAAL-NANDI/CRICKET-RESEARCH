from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PreTossSquadScheduleTests(unittest.TestCase):
    def test_official_xi_watcher_schedules_pre_toss_preview(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "*/5 * * * *"', workflow)
        self.assertIn("poll_official_xi.py --timeout-seconds 0", workflow)
        self.assertNotIn("--interval-seconds", workflow)
        self.assertNotIn("--timeout-seconds 240", workflow)
        self.assertIn('minimum 5-minute interval', workflow)
        self.assertIn('out.write("pre_match="', workflow)
        self.assertIn('pre_match=watch_start <= now < kickoff', workflow)
        self.assertIn("active=watch_start <= now", workflow)
        self.assertIn("steps.window.outputs.pre_match == 'true'", workflow)
        self.assertIn("steps.verify.outputs.confirmed != 'true'", workflow)
        preview = workflow.split("      - name: Dispatch complete squad preview for this fixture", 1)[1].split(
            "      - name: Dispatch final XI report build for this fixture", 1
        )[0]
        self.assertIn("gh workflow run research-only.yml", preview)
        self.assertIn("Telegram delivery is governed by GOOGLE IT report completeness, not XI status", preview)
        self.assertNotIn("gh workflow run build-report.yml", preview)

    def test_final_xi_delivery_requires_verified_xi(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        final_dispatch = workflow.split("      - name: Dispatch final XI report build for this fixture", 1)[1]
        self.assertIn("steps.verify.outputs.confirmed == 'true'", final_dispatch)
        self.assertIn("gh workflow run build-report.yml", final_dispatch)
        self.assertIn('live_refresh=true', final_dispatch)
        self.assertIn('dry_run=false', final_dispatch)

    def test_setup2_collects_full_squads_before_applying_verified_xi(self):
        research = (ROOT / ".github" / "workflows" / "research-only.yml").read_text(encoding="utf-8")
        build = (ROOT / ".github" / "workflows" / "build-report.yml").read_text(encoding="utf-8")
        self.assertLess(research.index("python scripts/run_section_collectors.py"),
                        research.index("python scripts/fetch_match_squads.py --apply-verified-xi"))
        self.assertLess(build.index("python scripts/run_section_collectors.py"),
                        build.index("python scripts/enforce_t20_histories.py --mark"))
        self.assertLess(build.index("python scripts/enforce_t20_histories.py --mark"),
                        build.index("python scripts/fetch_match_squads.py --apply-verified-xi"))
        self.assertIn("if: steps.xi_finalize.outputs.confirmed == 'true'", research)
        self.assertIn("if: steps.refresh.outputs.xi_verified == 'true'", build)
        self.assertIn('FULL_PUBLISHED_SQUAD_HISTORY: "true"', research)
        self.assertIn('FULL_PUBLISHED_SQUAD_HISTORY: "true"', build)
        self.assertIn("--mark --full-published-squads", research)
        self.assertIn("--mark --full-published-squads", build)
        self.assertIn("python scripts/enforce_t20_histories.py --full-published-squads", build)
        self.assertIn("--preserve-published-squads", research)
        self.assertIn("--preserve-published-squads", build)
        self.assertNotIn("Apply verified XI and remove non-playing squad members", build)

    def test_watch_activation_is_one_hour_before_kickoff(self):
        workflow = (ROOT / ".github" / "workflows" / "official-xi-watcher.yml").read_text(encoding="utf-8")
        self.assertIn("watch_start=kickoff-timedelta(hours=1)", workflow)
        self.assertIn('if time_text.endswith(" IST"):', workflow)
        self.assertIn('elif time_text.endswith(" UTC"):', workflow)
        self.assertIn('explicit_tz=ZoneInfo("UTC")', workflow)
        self.assertIn('.astimezone(ZoneInfo("Asia/Kolkata"))', workflow)


if __name__ == "__main__":
    unittest.main()
