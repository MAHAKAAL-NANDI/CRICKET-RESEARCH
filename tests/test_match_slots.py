"""Two match slots must persist and delete independently."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MatchSlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.origin = self.tmp / "origin.git"
        self.work = self.tmp / "work"
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.work))
        self.git(self.work, "checkout", "-q", "-b", "main")
        shutil.copytree(ROOT / "scripts", self.work / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.work / "data" / "match2").mkdir(parents=True)
        for folder, name in (("data", "one"), ("data/match2", "two")):
            identity = {"team_1": f"Team {name}", "team_2": "Opponent", "date": "2026-12-20"}
            (self.work / folder / "fixture.json").write_text(json.dumps({"target_match": identity}))
            (self.work / folder / "research.json").write_text(json.dumps({"target_match": identity, "n": name}))
        self.git(self.work, "add", "data", "scripts")
        self.git(self.work, "commit", "-qm", "start")
        self.git(self.work, "push", "-q", "origin", "main")

    def git(self, cwd, *args):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            cwd=cwd, check=True, capture_output=True, text=True).stdout

    def run_script(self, slot, *args, **env):
        subprocess.run([sys.executable, *args], cwd=self.work, check=True, capture_output=True,
                       env={**os.environ, "MATCH_SLOT": slot, "GITHUB_OUTPUT": "", **env})

    def published(self, path):
        return json.loads(self.git(self.origin, "show", "main:" + path))

    def files(self):
        return self.git(self.origin, "ls-tree", "-r", "--name-only", "main", "data").split()

    def test_slot_two_update_leaves_slot_one_alone(self):
        self.run_script("2", "scripts/match_slot.py", "stage")
        identity = {"team_1": "Team two", "team_2": "Opponent", "date": "2026-12-20"}
        self.work.joinpath("data", "research.json").write_text(
            json.dumps({"target_match": identity, "n": "two", "x": 1}))
        self.run_script("2", "scripts/persist_research_data.py")
        self.assertEqual(self.published("data/match2/research.json"),
                         {"target_match": identity, "n": "two", "x": 1})
        self.assertEqual(self.published("data/research.json")["n"], "one")
        self.assertEqual(self.published("data/fixture.json")["target_match"]["team_1"], "Team one")

    def test_cleanup_deletes_only_the_finished_match(self):
        for slot, expected_files in (("2", ["data/fixture.json", "data/research.json"]),
                                     ("1", ["data/research.json"])):
            self.run_script(slot, "scripts/match_slot.py", "stage")
            (self.work / "data" / "research.json").write_text("{}")
            self.run_script("2" if slot== "2" else "1", "scripts/persist_research_data.py", MATCH_CLEANED="true")
            self.assertEqual(self.files(), expected_files)
        self.assertEqual(self.published("data/research.json"), {})

    def test_opencricket_profile_quota_is_capped_across_workflows(self):
        # build-report delegates to the central registry; research-only retains
        # its explicit collector steps for its independent workflow path.
        registry = (ROOT / "scripts/source_hub.py").read_text(encoding="utf-8")
        adapter = registry.split('"command": "fetch_opencricket_profiles.py"', 1)[1].split("}", 1)[0]
        match = re.search(r'"OPENCRICKET_MAX_PLAYERS":\s*"?(\d+)"?', adapter)
        self.assertIsNotNone(match, "central OpenCricket adapter must configure the player cap")
        self.assertLessEqual(int(match.group(1)), 5)
        workflow = (ROOT / ".github/workflows/research-only.yml").read_text(encoding="utf-8")
        values = [int(value) for value in re.findall(r"OPENCRICKET_MAX_PLAYERS:\s*['\"]?(\d+)", workflow)]
        self.assertTrue(values, "research-only workflow must configure the OpenCricket player cap")
        self.assertTrue(all(value <= 5 for value in values), "research-only workflow exceeds the Starter API budget")
        profiles = (ROOT / "scripts/fetch_opencricket_profiles.py").read_text(encoding="utf-8")
        self.assertIn('OPENCRICKET_MAX_PLAYERS", "5"', profiles)
        monitor = (ROOT / ".github/workflows/cricbuzz-dismissal-monitor.yml").read_text(encoding="utf-8")
        self.assertNotIn("fetch_opencricket_profiles.py", monitor)

    def test_telegram_delivery_supports_validated_squad_preview_and_final_xi(self):
        text = (ROOT / ".github/workflows/build-report.yml").read_text(encoding="utf-8")
        step = text.split("- name: Send exact-format report image to Telegram")[1]
        condition = next(line for line in step.splitlines() if line.strip().startswith("if:"))
        self.assertIn("steps.report_gate.outputs.ready == 'true'", condition)
        self.assertIn("steps.delivery.outputs.send == 'true'", condition)
        self.assertIn("id: report_gate", text)
        self.assertIn("FINAL_READY: ${{ steps.readiness.outputs.ready }}", text)
        self.assertIn("XI_CONFIRMED: ${{ steps.readiness.outputs.xi_confirmed }}", text)
        self.assertIn("PREVIEW_READY: ${{ steps.squad_preview.outputs.ready }}", text)
        self.assertIn('echo "stage=final_xi" >> "$GITHUB_OUTPUT"', text)
        self.assertIn('echo "stage=squad_preview" >> "$GITHUB_OUTPUT"', text)
        self.assertIn("steps.delivery.outputs.send == 'true'", condition)
        self.assertIn('expected_stage = "final_xi"', text)
        self.assertIn('expected_stage = "squad_preview"', text)
        self.assertIn('if report_stage == "final_xi":', text)
        self.assertIn('elif report_stage == "squad_preview":', text)
        self.assertIn("PREVIEW_READY: ${{ steps.squad_preview.outputs.ready }}", text)
        self.assertIn("Verify full-squad preview readiness", text)
        self.assertIn("validate_squad_preview.py", text)
        self.assertIn("squad_preview (validated complete published-squad report)", text)
        receipt = text.split("- name: Record confirmed Telegram report delivery")[1]
        receipt_condition = next(line for line in receipt.splitlines() if line.strip().startswith("if:"))
        self.assertIn("steps.report_gate.outputs.ready == 'true'", receipt_condition)
        self.assertIn("steps.delivery.outputs.send == 'true'", receipt_condition)
        preview = (ROOT / ".github/workflows/send-squad-preview.yml").read_text(encoding="utf-8")
        self.assertIn("Full-Squad Pre-Toss Report Refresh", preview)
        self.assertIn("gh workflow run build-report.yml", preview)
        self.assertNotIn("api.telegram.org", preview)
        self.assertNotIn("sendPhoto", preview)


if __name__ == "__main__":
    unittest.main()
