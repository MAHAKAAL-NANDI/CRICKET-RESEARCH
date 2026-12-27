import copy
import json
import tempfile
import unittest
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from scripts import google_it_handoff_manifest as manifest


def sample_package():
    return {
        "target_match": {
            "team_1": "Brisbane Heat",
            "team_2": "Adelaide Strikers",
            "competition": "Big Bash League",
            "date": "2026-12-28",
            "time": "1:45 PM IST",
            "venue": "The Gabba",
            "format": "T20",
            "gender": "male",
        },
        "h2h_last_5": [{"source": "https://example.com/h2h"}],
        "teams": [{"name": "Brisbane Heat"}, {"name": "Adelaide Strikers"}],
    }


class GoogleITHandoffManifestTests(unittest.TestCase):
    def test_create_and_verify_manifest(self):
        data = manifest.create(sample_package())
        manifest.verify(data)
        self.assertEqual(data[manifest.MANIFEST_KEY]["required_sections"], list(manifest.REQUIRED_SECTIONS))
        self.assertEqual(data[manifest.MANIFEST_KEY]["section_status"],
                         {name: "COMPLETE" for name in manifest.REQUIRED_SECTIONS})

    def test_rejects_modified_package_after_manifest_creation(self):
        data = manifest.create(sample_package())
        data["h2h_last_5"].append({"source": "https://tampered.example"})
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            manifest.verify(data)

    def test_rejects_fixture_identity_change(self):
        data = manifest.create(sample_package())
        data["target_match"]["venue"] = "Different Ground"
        with self.assertRaisesRegex(ValueError, "fixture identity"):
            manifest.verify(data)

    def test_rejects_missing_competition_or_scheduled_time(self):
        data = sample_package()
        data["target_match"]["time"] = ""
        with self.assertRaisesRegex(ValueError, "time"):
            manifest.create(data)

    def test_rejects_stale_manifest(self):
        data = manifest.create(sample_package())
        data[manifest.MANIFEST_KEY]["created_at"] = (
            datetime.now(timezone.utc) - timedelta(hours=25)
        ).isoformat()
        with self.assertRaisesRegex(ValueError, "24-hour"):
            manifest.verify(data)

    def test_rejects_incomplete_section_status(self):
        data = manifest.create(sample_package())
        data[manifest.MANIFEST_KEY]["section_status"]["venue"] = "PENDING"
        with self.assertRaisesRegex(ValueError, "incomplete"):
            manifest.verify(data)

    def test_cli_verify_reads_and_checks_saved_package(self):
        data = manifest.create(sample_package())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "research.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(manifest, "RESEARCH", path), patch.object(sys, "argv", ["google_it_handoff_manifest.py", "--verify"]):
                self.assertEqual(manifest.main(), 0)


if __name__ == "__main__":
    unittest.main()
