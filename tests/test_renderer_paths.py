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
        "same_ground_last_5": {
            "verified": True,
            "coverage_complete": True,
            "coverage_by_team": {"A": 5, "B": 5},
            "by_team": {
                "A": [dict(item, team="A", opponent="B") for item in GOOD],
                "B": [dict(item, team="B", opponent="A") for item in GOOD],
            },
        },
        "team_last_5": {"A": [form, dict(form, date="2026-12-30", score="402/1")], "B": []},
    }


class RendererPathTests(unittest.TestCase):
    def render(self, data=None):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copytree(ROOT / "scripts", tmp / "scripts")
        (tmp / "data").mkdir()
        (tmp / "output").mkdir()
        data = data or fixture()
        (tmp / "data" / "research.json").write_text(json.dumps(data), encoding="utf-8")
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
        output = self.drawn(self.render(), section)
        for item in included:
            with self.subTest(shown=item["score"]):
                self.assertIn(item["score"].split(" vs ")[0], output)
        for item in excluded:
            with self.subTest(hidden=item["score"]):
                self.assertNotIn(item["score"].split(" vs ")[0], output)

    def test_h2h(self):
        self.check("h2h", GOOD, list(NEVER.values()) + [OTHER_TEAMS])

    def test_venue(self):
        self.check("venue", GOOD + [OTHER_TEAMS], list(NEVER.values()) + [OTHER_GROUND])

    def test_ground(self):
        self.check("ground", GOOD, list(NEVER.values()) + [OTHER_GROUND])

    def test_form(self):
        output = self.drawn(self.render(), "form")
        self.assertIn("401/1", output)
        self.assertNotIn("402/1", output)

    def test_venue_metrics_exclude_abandoned_second_innings(self):
        namespace = self.render()
        data = namespace["DATA"]
        records = []
        for i in range(9):
            first = 100
            second = 90 if i == 0 else 110 + i
            result = "A won by 10 runs" if i == 0 else "B won by 5 wickets"
            records.append({
                "date": f"2026-12-{i+1:02d}", "teams": "A vs B",
                "score": f"{first}/1 vs {second}/9", "result": result,
                "venue": "Ground X, City", "source": "https://example.test/match"
            })
        records.append({
            "date": "2026-12-20", "teams": "A vs B",
            "score": "999/1 vs 28/0", "result": "No result",
            "venue": "Ground X, City", "source": "https://example.test/abandoned"
        })
        data["venue_last_10_matches"] = records
        texts = []
        real = ImageDraw.ImageDraw.text

        def record_text(draw, xy, text, *args, **kwargs):
            texts.append(str(text))
            return real(draw, xy, text, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", record_text):
            namespace["venue"]()
        output = "\\n".join(texts)
        self.assertIn("AVG 2ND", output)
        self.assertIn("111.8", output)
        self.assertIn("HIGHEST", output)
        self.assertIn("118", output)
        self.assertIn("LOWEST", output)
        self.assertIn("90", output)
        self.assertIn("H. CHASE", output)
        self.assertIn("L. DEFENCE", output)
        self.assertIn("100", output)

    def test_dismissed_player_remains_in_confirmed_xi_history_table(self):
        data = fixture()
        data["target_match"]["time"] = "12:00 PM IST"
        data["target_match"]["cricbuzz_match_id"] = "fixture-123"
        xi = {
            "status": "confirmed",
            "target_match_key": f"A|B|{TARGET}",
            "teams": {
                name: [f"{name} Player {i}" for i in range(11)]
                for name in "AB"
            },
        }
        data["official_playing_xi"] = xi
        data["live_state"] = {
            "match_id": "fixture-123",
            "dismissed_players": ["A Player 0"],
            "live_display": {},
        }
        namespace = self.render(data)
        self.assertIn("A Player 0", [p["name"] for p in namespace["A"]["players"]])
        texts = []
        real = ImageDraw.ImageDraw.text

        def record_text(draw, xy, text, *args, **kwargs):
            texts.append(str(text))
            return real(draw, xy, text, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", record_text):
            namespace["players"](namespace["A"], namespace["RX"], namespace["SY"] + 368, 700, "#17365D")
        rendered = "\\n".join(texts)
        self.assertIn("A Player 0", rendered)
        self.assertIn("OFFICIAL PLAYING XI", rendered)

    def test_pre_xi_squad_table_shows_full_bat_ball_history_columns(self):
        namespace = self.render()
        texts = []
        real = ImageDraw.ImageDraw.text

        def record_text(draw, xy, text, *args, **kwargs):
            texts.append(str(text))
            return real(draw, xy, text, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", record_text):
            namespace["players"](namespace["A"], namespace["RX"], namespace["SY"] + 368, 700, "#17365D")
        rendered = "\\n".join(texts)
        self.assertIn("PUBLISHED SQUAD PLAYER", rendered)
        self.assertIn("A Player 0", rendered)
        self.assertIn("SOURCED", rendered)
        self.assertIn("BAT", rendered)
        self.assertIn("BALL", rendered)
        self.assertIn("10", rendered)
        self.assertNotIn("LAST 10 MATCHES", rendered)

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

    def test_reference_palette_stripes_and_team_accents(self):
        namespace = self.render()
        self.assertEqual(namespace["TEAM_A"], "#FF5A00")
        self.assertEqual(namespace["TEAL"], "#0095A8")
        self.assertEqual(namespace["GREEN"], "#2BD67B")
        self.assertEqual(namespace["RED"], "#B83A2E")
        self.assertEqual(namespace["WHITE"], "#0E0E0E")
        self.assertEqual(namespace["PALE"], "#080808")
        self.assertNotEqual(namespace["WHITE"], namespace["PALE"])
        source = (ROOT / "scripts/render_template_image.py").read_text(encoding="utf-8")
        self.assertIn('"#1B7F4B" if s=="W"', source)
        self.assertIn('"#B83A2E" if s=="L"', source)
        image = namespace["im"]
        layout = namespace["LAYOUT"]
        stripe_width = round(80 * namespace["SCALE"] * layout)
        self.assertEqual(image.getpixel((0, 0)), (28, 8, 8))
        self.assertEqual(image.getpixel((stripe_width + 1, 0)), (34, 20, 6))

    def test_reference_sections_draw_in_expected_order_and_venue_full_width(self):
        source = (ROOT / "scripts/render_template_image.py").read_text(encoding="utf-8")
        venue_geometry = "x,y,w,h=20,SY,1112,330"
        self.assertIn(venue_geometry, source)
        draw_start = source.index("# Draw in the approved PDF sequence:")
        draw_calls = source[draw_start:]
        positions = [draw_calls.index(token) for token in
                     ("venue()", "h2h();form();ground()", "players(A,", "players(B,")]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('"/usr/share/fonts/truetype/space-grotesk/SpaceGrotesk-Bold.ttf"', source)
        self.assertIn('"/usr/share/fonts/truetype/inter/Inter-Regular.ttf"', source)

    def test_renderer_rejects_stale_xi_and_uses_shared_fixture_time(self):
        source = (ROOT / "scripts/render_template_image.py").read_text(encoding="utf-8")
        self.assertIn('XI.get("target_match_key") != expected_key', source)
        self.assertIn("kickoff=parse_fixture_kickoff(MATCH)", source)


if __name__ == "__main__":
    unittest.main()
