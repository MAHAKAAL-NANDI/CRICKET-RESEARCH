import unittest
from enforce_t20_histories import normalize_histories, target_gender\nfrom validate_research_ready import fixture_gender


class T20HistoryGenderTests(unittest.TestCase):
    def player(self, gender):
        return {"name": "Player", "recent_matches": [
            {"format": "T20I", "gender": gender, "match_id": str(i)}
            for i in range(1, 13)
        ]}

    def test_mens_t20_keeps_mens_records_and_excludes_womens(self):
        data = {"target_match": {"team_1": "India", "team_2": "Sri Lanka", "format": "T20I"},
                "teams": [{"players": [self.player("male"), self.player("female")]}]}
        normalize_histories(data)
        self.assertEqual(len(data["teams"][0]["players"][0]["recent_matches"]), 10)
        self.assertEqual(data["teams"][0]["players"][1]["recent_matches"], [])

    def test_womens_t20_preserves_womens_history(self):
        data = {"target_match": {"team_1": "India W", "team_2": "Sri Lanka W", "format": "T20I"},
                "teams": [{"players": [self.player("female")]}]}
        normalize_histories(data)
        self.assertEqual(target_gender(data["target_match"]), "female")
        self.assertEqual(len(data["teams"][0]["players"][0]["recent_matches"]), 10)

    def test_explicit_fixture_gender_overrides_names(self):
        self.assertEqual(target_gender({"team_1": "India", "team_2": "Sri Lanka", "gender": "female"}), "female")


if __name__ == "__main__":
    unittest.main()
