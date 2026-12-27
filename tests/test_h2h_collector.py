import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch_h2h_cricsheet import collect_h2h, has_complete_h2h
from fetch_team_last_5_cricsheet import team_norm


def sample_match(date="2026-01-01"):
    def innings(team, runs):
        return {
            "team": team,
            "overs": [{"over": 0, "deliveries": [
                {"batter": "A", "bowler": "B", "non_striker": "C",
                 "runs": {"batter": runs, "extras": 0, "total": runs}}
            ]}],
        }
    return {
        "info": {
            "dates": [date], "match_type": "T20", "gender": "male",
            "teams": ["Alpha", "Beta"], "venue": "Test Ground",
            "event": {"name": "Test T20"},
            "outcome": {"winner": "Alpha", "by": {"runs": 10}},
        },
        "innings": [innings("Alpha", 150), innings("Beta", 140)],
    }


class H2HCollectorTests(unittest.TestCase):
    def archive(self, payloads):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            for i, payload in enumerate(payloads):
                archive.writestr(f"match-{i}.json", json.dumps(payload))
        return buf.getvalue()

    def test_collects_only_exact_prior_meetings_and_keeps_newest_five(self):
        rows = [sample_match(f"2026-01-{day:02d}") for day in range(1, 8)]
        data = {"target_match": {
            "team_1": "Alpha", "team_2": "Beta", "date": "2026-02-01",
            "format": "T20",
        }}
        count = collect_h2h(data, self.archive(rows))
        self.assertEqual(count, 5)
        self.assertEqual([row["date"] for row in data["h2h_last_5"]],
                         ["2026-01-07", "2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"])
        self.assertTrue(all(row["teams"] == "Alpha vs Beta" for row in data["h2h_last_5"]))
        self.assertTrue(all(row["source"].startswith("https://") for row in data["h2h_last_5"]))
        self.assertTrue(has_complete_h2h(data))

    def test_excludes_future_and_non_head_to_head_fixtures(self):
        prior = sample_match("2026-01-01")
        future = sample_match("2026-03-01")
        other = sample_match("2026-01-02")
        other["info"]["teams"] = ["Alpha", "Gamma"]
        data = {"target_match": {
            "team_1": "Alpha", "team_2": "Beta", "date": "2026-02-01",
            "format": "T20",
        }}
        count = collect_h2h(data, self.archive([prior, future, other]))
        self.assertEqual(count, 1)
        self.assertEqual(data["h2h_last_5"][0]["date"], "2026-01-01")
        self.assertFalse(has_complete_h2h(data))


    def test_domestic_franchise_names_match_cricsheet_short_names(self):
        payload = sample_match("2026-01-01")
        payload["info"]["teams"] = ["Otago", "Canterbury"]
        payload["innings"][0]["team"] = "Otago"
        payload["innings"][1]["team"] = "Canterbury"
        payload["info"]["outcome"] = {"winner": "Otago", "by": {"runs": 5}}
        data = {"target_match": {
            "team_1": "Otago Volts", "team_2": "Canterbury Kings",
            "date": "2026-02-01", "format": "T20",
        }}
        self.assertEqual(team_norm("Otago Volts"), team_norm("Otago"))
        self.assertEqual(team_norm("Canterbury Kings"), team_norm("Canterbury"))
        count = collect_h2h(data, self.archive([payload]))
        self.assertEqual(count, 1)
        self.assertEqual(data["h2h_last_5"][0]["teams"],
                         "Otago Volts vs Canterbury Kings")

    def test_cached_panel_must_be_exact_fixture_and_unique(self):
        rows = [sample_match(f"2026-01-{day:02d}") for day in range(1, 6)]
        data = {"target_match": {
            "team_1": "Alpha", "team_2": "Beta", "date": "2026-02-01",
            "format": "T20",
        }}
        collect_h2h(data, self.archive(rows))
        self.assertTrue(has_complete_h2h(data))
        data["target_match"]["team_2"] = "Gamma"
        self.assertFalse(has_complete_h2h(data))

    def test_cached_panel_rejects_duplicate_match_ids(self):
        rows = [sample_match(f"2026-01-{day:02d}") for day in range(1, 6)]
        data = {"target_match": {
            "team_1": "Alpha", "team_2": "Beta", "date": "2026-02-01",
            "format": "T20",
        }}
        collect_h2h(data, self.archive(rows))
        data["h2h_last_5"][1]["match_id"] = data["h2h_last_5"][0]["match_id"]
        self.assertFalse(has_complete_h2h(data))


if __name__ == "__main__":
    unittest.main()
