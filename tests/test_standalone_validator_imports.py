import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class StandaloneValidatorImportTests(unittest.TestCase):
    def test_squad_preview_validator_can_be_invoked_as_workflow_script(self):
        result = subprocess.run(
            [sys.executable, "scripts/validate_squad_preview.py"],
            cwd=ROOT, text=True, capture_output=True, timeout=30,
        )
        combined = result.stdout + result.stderr
        self.assertNotIn("ModuleNotFoundError: No module named 'scripts'", combined)

    def test_final_readiness_validator_can_be_invoked_as_workflow_script(self):
        result = subprocess.run(
            [sys.executable, "scripts/validate_research_ready.py"],
            cwd=ROOT, text=True, capture_output=True, timeout=30,
        )
        combined = result.stdout + result.stderr
        self.assertNotIn("ModuleNotFoundError: No module named 'scripts'", combined)


if __name__ == "__main__":
    unittest.main()
