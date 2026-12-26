import unittest
from enforce_t20_histories import normalize_histories, target_gender


class T20HistoryGenderTests(unittest.TestCase):
    def player(self, name, gender):
        return {"name": name, "recent_matches": [
            {"format": "T20I", "gender": gender, "match_id": str(i)}
            for i in range(1, 13)
        ]}

    def confirmed_xi(self, team1, team2, players1, players2=None):
        key = f"{team1}|{team2}|2026-12-26"
        names1 = list(players1) + [f"{team1} reserve {i}" for i in range(1, 12-len(players1))]
        names2 = list(players2 or []) + [f"{team2} reserve {i}" for i in range(1, 12-len(players2 or []))]
        return {"status": "confirmed", "target_match_key": key,
                "teams": {team1: names1, team2: names2}}

    def test_mens_t20_keeps_mens_records_and_excludes_womens(self):
        data = {"target_match": {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-26", "format": "T20I"},
                "teams": [{"name": "India", "players": [self.player("Player", "male"), self.player("Player Female", "female")]},
                          {"name": "Sri Lanka", "players": []}]}
        data["official_playing_xi"] = self.confirmed_xi("India", "Sri Lanka", ["Player", "Player Female"])
        normalize_histories(data)
        self.assertEqual(len(data["teams"][0]["players"][0]["recent_matches"]), 10)
        self.assertEqual(data["teams"][0]["players"][1]["recent_matches"], [])

    def test_womens_t20_preserves_womens_history(self):
        data = {"target_match": {"team_1": "India W", "team_2": "Sri Lanka W", "date": "2026-12-26", "format": "T20I"},
                "teams": [{"name": "India W", "players": [self.player("Player", "female")]},
                          {"name": "Sri Lanka W", "players": []}]}
        data["official_playing_xi"] = self.confirmed_xi("India W", "Sri Lanka W", ["Player"])
        normalize_histories(data)
        self.assertEqual(target_gender(data["target_match"]), "female")
        self.assertEqual(len(data["teams"][0]["players"][0]["recent_matches"]), 10)

    def test_pending_xi_preserves_squad_histories_for_pre_toss_research(self):
        player = self.player("Squad Player", "male")
        data = {"target_match": {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-26", "format": "T20I"},
                "official_playing_xi": {"status": "pending"},
                "teams": [{"name": "India", "players": [player]}, {"name": "Sri Lanka", "players": []}]}
        normalize_histories(data)
        self.assertEqual(len(player["recent_matches"]), 10)
        self.assertNotEqual(player.get("history_status"), "pending_official_xi")

    def test_non_xi_squad_member_history_is_cleared(self):
        xi_player = self.player("Confirmed Player", "male")
        reserve = self.player("Reserve", "male")
        data = {"target_match": {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-26", "format": "T20I"},
                "teams": [{"name": "India", "players": [xi_player, reserve]}, {"name": "Sri Lanka", "players": []}]}
        data["official_playing_xi"] = self.confirmed_xi("India", "Sri Lanka", ["Confirmed Player"])
        normalize_histories(data)
        self.assertEqual(len(xi_player["recent_matches"]), 10)
        self.assertEqual(reserve["recent_matches"], [])

    def test_pending_xi_preserves_histories_for_non_t20_format_too(self):
        player = self.player("Squad Player", "male")
        data = {"target_match": {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-26", "format": "ODI"},
                "official_playing_xi": {"status": "pending"},
                "teams": [{"name": "India", "players": [player]}, {"name": "Sri Lanka", "players": []}]}
        normalize_histories(data)
        self.assertEqual(len(player["recent_matches"]), 12)

    def test_explicit_fixture_gender_overrides_names(self):
        self.assertEqual(target_gender({"team_1": "India", "team_2": "Sri Lanka", "gender": "female"}), "female")

    def test_mens_t20_keeps_it20_records(self):
        player = self.player("IT20 Player", "male")
        for row in player["recent_matches"]:
            row["format"] = "IT20"
        data = {"target_match": {"team_1": "Sydney Sixers", "team_2": "Brisbane Heat",
                                 "date": "2026-12-26", "format": "T20"},
                "official_playing_xi": {"status": "pending"},
                "teams": [{"name": "Sydney Sixers", "players": [player]},
                          {"name": "Brisbane Heat", "players": []}]}
        normalize_histories(data)
        self.assertEqual(len(player["recent_matches"]), 10)
        self.assertTrue(all(row["format"] == "IT20" for row in player["recent_matches"]))


if __name__ == "__main__":
    unittest.main()
