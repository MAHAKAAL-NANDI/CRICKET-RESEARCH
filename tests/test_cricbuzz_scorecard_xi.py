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

    def test_does_not_accept_incomplete_playing_xi(self):
        html = '<h1>playing XI</h1><a href="/profiles/1/a"><span>One Player</span></a><h1>bench</h1>'
        data = {"teams": [{"name": "India", "players": [{"name": "One Player"}]},
                          {"name": "Sri Lanka", "players": [{"name": "Other Player"}]}]}
        selected, error = poll.scorecard_xis(html, data, ["India", "Sri Lanka"])
        self.assertEqual(selected, {})
        self.assertIn("found 1/11", error)


if __name__ == "__main__":
    unittest.main()
