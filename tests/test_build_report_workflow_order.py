from pathlib import Path
import unittest


class BuildReportWorkflowOrderingTests(unittest.TestCase):
    def test_repository_tests_run_before_fixture_loader_resets_research(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github"
            / "workflows"
            / "build-report.yml"
        ).read_text(encoding="utf-8")
        tests_step = workflow.index("- name: Test dismissal logic")
        fixture_load_step = workflow.index("- name: Load active fixture from data/fixture.json")
        cricbuzz_binding_step = workflow.index("- name: Bind Cricbuzz match ID when available")
        self.assertLess(tests_step, fixture_load_step)
        self.assertLess(fixture_load_step, cricbuzz_binding_step)


if __name__ == "__main__":
    unittest.main()
