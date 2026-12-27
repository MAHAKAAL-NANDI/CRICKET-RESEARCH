import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from import_research_artifact import import_research_artifact


class ImportResearchArtifactTests(unittest.TestCase):
    def _write_artifact(self, root: Path, fixture: dict, research: dict, complete: bool = True):
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "output").mkdir(parents=True, exist_ok=True)
        (root / "data/fixture.json").write_text(json.dumps(fixture), encoding="utf-8")
        (root / "data/research.json").write_text(json.dumps(research), encoding="utf-8")
        (root / "output/section_research_status.json").write_text(
            json.dumps({"complete": complete, "sections": []}), encoding="utf-8"
        )
        (root / "output/source_hub.json").write_text(json.dumps({"records": []}), encoding="utf-8")
        (root / "output/venue_last10_stats.json").write_text(json.dumps({"sample_size": 10}), encoding="utf-8")
        (root / "output/cricket_match_analysis.png").write_bytes(b"validated-preview-image")
        (root / "output/cricket_research_report.xlsx").write_bytes(b"validated-preview-workbook")

    def test_imports_research_files_for_exact_fixture(self):
        fixture = {"target_match": {
            "team_1": "Sydney Thunder", "team_2": "Melbourne Renegades",
            "date": "2026-12-27", "venue": "ENGIE Stadium, Sydney, Australia",
            "format": "T20",
        }}
        research = {**fixture, "teams": [], "h2h_last_5": []}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifact = root / "artifact"
            destination = root / "workspace"
            expected = root / "expected_fixture.json"
            self._write_artifact(artifact, fixture, research)
            expected.write_text(json.dumps(fixture), encoding="utf-8")
            output = root / "github_output.txt"
            import_research_artifact(artifact, expected, destination)
            self.assertEqual(json.loads((destination / "data/research.json").read_text()), research)
            self.assertTrue((destination / "output/source_hub.json").is_file())
            self.assertTrue((destination / "output/cricket_match_analysis.png").is_file())
            self.assertTrue((destination / "output/cricket_research_report.xlsx").is_file())

    def test_rejects_artifact_for_different_fixture(self):
        fixture = {"target_match": {
            "team_1": "Sydney Thunder", "team_2": "Melbourne Renegades",
            "date": "2026-12-27", "venue": "ENGIE Stadium, Sydney, Australia",
            "format": "T20",
        }}
        other = {"target_match": {**fixture["target_match"], "date": "2026-12-28"}}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifact = root / "artifact"
            expected = root / "expected_fixture.json"
            destination = root / "workspace"
            self._write_artifact(artifact, other, other)
            expected.write_text(json.dumps(fixture), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fixture mismatch"):
                import_research_artifact(artifact, expected, destination)
            self.assertFalse((destination / "data/research.json").exists())

    def test_reusable_report_workflow_imports_upstream_artifact(self):
        root = Path(__file__).resolve().parents[1]
        caller = (root / ".github/workflows/research-only.yml").read_text(encoding="utf-8")
        reusable = (root / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn("use_research_artifact: true", caller)
        self.assertIn("actions/download-artifact@v4", reusable)
        self.assertIn("python scripts/import_research_artifact.py", reusable)
        self.assertIn("artifact_imported and not artifact_complete", reusable)
        self.assertIn("if artifact_imported and artifact_complete:", reusable)
        self.assertIn("inputs.use_research_artifact != true", reusable)

    def test_rejects_artifact_missing_section_audit(self):
        fixture = {"target_match": {
            "team_1": "Sydney Thunder", "team_2": "Melbourne Renegades",
            "date": "2026-12-27", "venue": "ENGIE Stadium, Sydney, Australia",
            "format": "T20",
        }}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifact = root / "artifact"
            (artifact / "data").mkdir(parents=True)
            (artifact / "data/fixture.json").write_text(json.dumps(fixture), encoding="utf-8")
            (artifact / "data/research.json").write_text(json.dumps(fixture), encoding="utf-8")
            expected = root / "expected_fixture.json"
            expected.write_text(json.dumps(fixture), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing required files"):
                import_research_artifact(artifact, expected, root / "workspace")


if __name__ == "__main__":
    unittest.main()
