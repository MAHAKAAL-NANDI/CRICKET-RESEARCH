"""Regression tests for the content-trimmed report PNG gate."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "scripts" / "validate_rendered_report.py"


class RenderedReportValidatorTests(unittest.TestCase):
    def run_validator(self, width, height):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            output.mkdir()
            image = Image.new("RGB", (width, height), "white")
            # Exercise dimension checks with a non-uniform raster.
            ImageDraw.Draw(image).rectangle((100, 100, 900, 700), fill="black")
            # Guarantee pixel-level contrast even if drawing behavior changes.
            image.putpixel((width - 2, height - 2), (17, 83, 149))
            image.save(output / "cricket_match_analysis.png")
            return subprocess.run(
                [sys.executable, str(VALIDATOR)],
                cwd=tmp,
                capture_output=True,
                text=True,
            )

    def test_accepts_content_trimmed_height_in_supported_bounds(self):
        result = self.run_validator(2800, 3913)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("content-trim bounds", result.stdout)
        self.assertNotIn("canonical", result.stdout.lower())

    def test_rejects_wrong_width(self):
        result = self.run_validator(2798, 3913)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("content-trimmed PNG", result.stderr)

    def test_rejects_height_above_source_canvas_bound(self):
        result = self.run_validator(2800, 7201)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("content-trimmed PNG", result.stderr)


if __name__ == "__main__":
    unittest.main()
