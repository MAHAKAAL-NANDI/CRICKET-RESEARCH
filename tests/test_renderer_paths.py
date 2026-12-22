"""Run the real image renderer on fixture data and check the text it draws."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from source_hub import build_hub

TARGET = "2026-12-24"


def row(date, score, teams="A vs B", venue="Ground X", result="A won by 5 runs"):
    return {"date": date, "teams": teams, "venue": venue, "result": result,
            "score": f"{score}/1 vs 90/9"}


GOOD = [row(f"2026-12-0{i}", 100 + i) for i in range(1, 6)]
NEVER = {
    "scheduled": row("2026-12-23", 201, result="Scheduled"),
    "same day": row(TARGET, 202),
    "future": row("2026-12-30", 203),
}
OTHER_TEAMS = row("2026-11-01", 301, teams="C vs D")
OTHER_GROUND = row("2026-11-02", 302, venue="Elsewhere")


def fixture():
    rows = GOOD + list(NEVER.values()) + [OTHER_TEAMS, OTHER_GROUND]
    form = {"date": "2026-12-20", "opponent": "C", "score": "401/1",
            "opponent_score": "90/9", "result": "W"}
    return {
        "target_match": {"team_1": "A", "team_2": "B", "date": TARGET, "venue": "Ground X, City"},
        "squad_source": {"fixture_key": f"A|B|{TARGET}", "status": "published_squad"},
        "teams": [{"name": n, "players": [{"name": f"{n} Player {i}"} for i in range(11)]}
                  for n in "AB"],
        "h2h_last_5": rows,
        "venue_last_10_matches": rows,
        "same_ground_last_5": {"verified": True, "matches": rows},
        "team_last_5": {"A": [form, dict(form, date="2026-12-30", score="402/1")], "B": []},
    }


class RendererPathTests(unittest.TestCase):
    def render(self, use_hub):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copytree(ROOT / "scripts", tmp / "scripts")
        (tmp / "data").mkdir()
        (tmp / "output").mkdir()
        data = fixture()
        (tmp / "data" / "research.json").write_text(json.dumps(data), encoding="utf-8")
        if use_hub:
            (tmp / "output" / "source_hub.json").write_text(json.dumps(build_hub(data)), encoding="utf-8")
        path = tmp / "scripts" / "render_template_image.py"
        namespace = {"__file__": str(path), "__name__": "renderer_under_test"}
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), namespace)
        return namespace

    def drawn(self, namespace, section):
        texts = []
        real = ImageDraw.ImageDraw.text

        def record(draw, xy, text, *args, **kwargs):
            texts.append(str(text))
            return real(draw, xy, text, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", record):
            namespace[section]()
        return "\n".join(texts)

    def check(self, section, included, excluded):
        for use_hub in (False, True):
            output = self.drawn(self.render(use_hub), section)
            for item in included:
                with self.subTest(hub=use_hub, shown=item["score"]):
                    self.assertIn(item["score"].split(" vs ")[0], output)
            for item in excluded:
                with self.subTest(hub=use_hub, hidden=item["score"]):
                    self.assertNotIn(item["score"].split(" vs ")[0], output)

    def test_h2h(self):
        self.check("h2h", GOOD, list(NEVER.values()) + [OTHER_TEAMS])

    def test_venue(self):
        self.check("venue", GOOD + [OTHER_TEAMS], list(NEVER.values()) + [OTHER_GROUND])

    def test_ground(self):
        self.check("ground", GOOD, list(NEVER.values()) + [OTHER_GROUND])

    def test_form(self):
        for use_hub in (False, True):
            output = self.drawn(self.render(use_hub), "form")
            self.assertIn("401/1", output)
            self.assertNotIn("402/1", output)

    def test_workbook_builds(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copytree(ROOT / "scripts", tmp / "scripts")
        (tmp / "data").mkdir()
        (tmp / "output").mkdir()
        (tmp / "data" / "research.json").write_text(json.dumps(fixture()), encoding="utf-8")
        run = subprocess.run([sys.executable, str(tmp / "scripts" / "build_report.py")],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
