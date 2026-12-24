import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "poll_cricbuzz_playing_xi.py"
SPEC = importlib.util.spec_from_file_location("poll_cricbuzz_playing_xi", MODULE_PATH)
poll = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(poll)


class CricbuzzScorecardXITests(unittest.TestCase):
    def test_extracts_exact_eleven_from_each_playing_xi_column_and_ignores_bench(self):
        india = ["Vaibhav Sooryavanshi", "Abhishek Sharma", "Ishan Kishan", "Shreyas Iyer",
                 "Tilak Varma", "Naman Dhir", "Shivam Dube", "Axar Patel", "Arshdeep Singh",
                 "Varun Chakaravarthy", "Prince Yadav"]
        sri_lanka = ["Pathum Nissanka", "Lahiru Udara", "Kusal Mendis", "Kamindu Mendis",
                     "Janith Liyanage", "Dasun Shanaka", "Chamindu Wickramasinghe",
                     "Tharindu Ratnayake", "Maheesh Theekshana", "Eshan Malinga", "Nuwan Thushara"]
        anchors = "".join(
            f'<a href="https://www.cricbuzz.com/profiles/{i}/player"><span>{name}</span><div>Batter</div></a>'
            for i, name in enumerate(india + sri_lanka, 1)
        )
        html = f'<h1>playing XI</h1>{anchors}<h1>bench</h1><a href="/profiles/99/bench"><span>Bench Player</span></a>'
        data = {"teams": [
            {"name": "India", "players": [{"name": n} for n in india] + [{"name": "Mohammed Siraj"}]},
            {"name": "Sri Lanka", "players": [{"name": n} for n in sri_lanka] + [{"name": "Dushmantha Chameera"}]},
        ]}
        selected, error = poll.scorecard_xis(html, data, ["India", "Sri Lanka"])
        self.assertEqual(error, "")
        self.assertEqual(selected["India"], india)
        self.assertEqual(selected["Sri Lanka"], sri_lanka)

    def test_third_party_scorecard_xi_is_candidate_not_official_confirmation(self):
        import json
        import os
        import tempfile
        from scripts.xi_validation import validate_official_xi

        with tempfile.TemporaryDirectory() as directory:
            original_data = poll.DATA
            original_output = os.environ.get("GITHUB_OUTPUT")
            data_path = Path(directory) / "research.json"
            output_path = Path(directory) / "github_output.txt"
            poll.DATA = data_path
            os.environ["GITHUB_OUTPUT"] = str(output_path)
            data = {
                "target_match": {
                    "team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-24"
                }
            }
            selected = {
                "India": [f"India Player {i}" for i in range(11)],
                "Sri Lanka": [f"Sri Lanka Player {i}" for i in range(11)],
            }
            try:
                poll.store_unverified_candidate(
                    data, selected,
                    "https://www.cricbuzz.com/cricket-match-squads/151657/",
                    "India|Sri Lanka|2026-12-24",
                    "Cricbuzz live match-centre Playing XI panel",
                )
                saved = json.loads(data_path.read_text(encoding="utf-8"))
                self.assertEqual(saved["official_playing_xi"]["status"], "unconfirmed")
                self.assertEqual(saved["official_playing_xi_candidate"]["status"], "candidate_unverified")
                self.assertEqual(saved["official_playing_xi_candidate"]["teams"], selected)
                self.assertFalse(validate_official_xi(saved)[0])
                self.assertEqual(output_path.read_text(encoding="utf-8"), "confirmed=false\\n")
            finally:
                poll.DATA = original_data
                if original_output is None:
                    os.environ.pop("GITHUB_OUTPUT", None)
                else:
                    os.environ["GITHUB_OUTPUT"] = original_output

    def test_does_not_accept_incomplete_playing_xi(self):
        html = '<h1>playing XI</h1><a href="/profiles/1/a"><span>One Player</span></a><h1>bench</h1>'
        data = {"teams": [{"name": "India", "players": [{"name": "One Player"}]},
                          {"name": "Sri Lanka", "players": [{"name": "Other Player"}]}]}
        selected, error = poll.scorecard_xis(html, data, ["India", "Sri Lanka"])
        self.assertEqual(selected, {})
        self.assertIn("found 1/11", error)


if __name__ == "__main__":
    unittest.main()
