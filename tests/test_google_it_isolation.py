import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "scripts" / "google_it"
COPIED_MODULES = (
    "google_scorecard_bridge.py",
    "fetch_google_discovered_venue.py",
    "fetch_espncricinfo_statsguru_direct.py",
    "scorecard_validation.py",
    "espncricinfo_scorecard_parser.py",
    "venue_scorecard_collector.py",
    "venue_metrics.py",
    "venue_names.py",
    "readiness.py",
    "venue_filters.py",
    "run_google_it.py",\n    "section_search_loops.py",\n    "published_squad_collector.py",\n    "end_to_end_gate.py",
)


class GoogleItIsolationTests(unittest.TestCase):
    def test_every_copied_module_exists(self):
        for name in COPIED_MODULES:
            with self.subTest(name=name):
                self.assertTrue((PACKAGE / name).is_file())

    def test_copied_modules_do_not_import_data_room_python_modules(self):
        for name in COPIED_MODULES:
            source = (PACKAGE / name).read_text(encoding="utf-8")
            tree = ast.parse(source, filename=name)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    self.assertFalse(
                        module.startswith("scripts.") and not module.startswith("scripts.google_it"),
                        f"{name} imports DATA ROOM module {module}",
                    )
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith("scripts.") and not alias.name.startswith("scripts.google_it"),
                            f"{name} imports DATA ROOM module {alias.name}",
                        )

    def test_runtime_paths_are_google_it_namespaced(self):
        bridge = (PACKAGE / "google_scorecard_bridge.py").read_text(encoding="utf-8")
        player = (PACKAGE / "fetch_espncricinfo_statsguru_direct.py").read_text(encoding="utf-8")
        runner = (PACKAGE / "run_google_it.py").read_text(encoding="utf-8")
        self.assertIn('data/google_it/fixture.json', bridge)
        self.assertIn('data/google_it/research.json', bridge)
        self.assertIn('data/google_it/scorecard-cache.sqlite', bridge)
        self.assertIn('"data"/"google_it"/"research.json"', player)
        self.assertIn('data" / "google_it"', runner)
        readiness = (PACKAGE / "readiness.py").read_text(encoding="utf-8")
        self.assertNotIn("data/research.json", readiness)
        self.assertNotIn("scripts.validate_research_ready", readiness)

    def test_runner_does_not_execute_aggregate_only_venue_fallback(self):
        runner = (PACKAGE / "run_google_it.py").read_text(encoding="utf-8")
        self.assertIn("Aggregate-only venue summaries", runner)
        self.assertNotIn("fetch_google_discovered_venue.py", runner)\n        self.assertIn("run_section_search_loops", runner)\n        self.assertIn("published_squad_collector.py", runner)\n        self.assertIn("evaluate_report", runner)


if __name__ == "__main__":
    unittest.main()
