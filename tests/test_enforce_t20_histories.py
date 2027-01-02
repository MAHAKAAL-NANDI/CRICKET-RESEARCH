import unittest
import json
from scripts.history_verification import build_verification
from enforce_t20_histories import normalize_histories, target_gender


class T20HistoryGenderTests(unittest.TestCase):
    def player(self, name, gender):
        rows = []
        for i in range(1, 13):
            row = {
                "format": "T20I", "gender": gender, "match_id": f"match-{i}",
                "date": f"2026-12-{i:02d}", "opponent": f"Opponent {i}",
                "source": "https://cricsheet.org/downloads/all_json.zip",
                "source_name": "Cricsheet T20 archive",
                "batting": {"runs": 0}, "bowling": {"status": "did_not_bowl"},
            }
            raw = json.dumps({"match_id": i, "player": name, "gender": gender}).encode()
            row["verification"] = build_verification(
                "cricsheet", row["source"], raw, "2026-12-25T00:00:00+00:00",
                row, name,
            )
            rows.append(row)
        return {"name": name, "history_checked_at": "2026-12-25T00:00:00Z", "recent_matches": rows}

    def confirmed_xi(self, team1, team2, players1, players2=None):
        key = f"{team1}|{team2}|2026-12-26"
        names1 = list(players1) + [f"{team1} reserve {i}" for i in range(1, 12-len(players1))]
        names2 = list(players2 or []) + [f"{team2} reserve {i}" for i in range(1, 12-len(players2 or []))]
        return {"status": "confirmed", "target_match_key": key,
                "teams": {team1: names1, team2: names2}}

    def test_normalization_canonicalizes_source_name_and_row_provenance(self):
        player = self.player("Player", "male")
        data = {"target_match": {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-26", "format": "T20I"},
                "official_playing_xi": {"status": "pending"},
                "teams": [{"name": "India", "players": [player]}, {"name": "Sri Lanka", "players": []}]}
        normalize_histories(data)
        row = player["recent_matches"][0]
        self.assertEqual(row["source_name"], "Cricsheet T20 archive")
        self.assertEqual(row["source_url"], "https://cricsheet.org/downloads/all_json.zip")
        self.assertEqual(row["match_date"], row["date"])
        self.assertEqual(row["fetched_at"], player["history_checked_at"])

    def test_rows_without_known_or_explicit_source_name_are_not_verified(self):
        player = {"name": "Player", "history_checked_at": "2026-12-25T00:00:00Z", "recent_matches": [{
            "format": "T20I", "gender": "male", "match_id": "unmapped-1",
            "date": "2026-12-01", "opponent": "Opponent",
            "source": "https://unknown-scorecards.example/match/1",
            "batting": {"runs": 0}, "bowling": {"status": "did_not_bowl"},
        }]}
        data = {"target_match": {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-26", "format": "T20I"},
                "official_playing_xi": {"status": "pending"},
                "teams": [{"name": "India", "players": [player]}, {"name": "Sri Lanka", "players": []}]}
        normalize_histories(data)
        self.assertEqual(player["recent_matches"], [])
        self.assertEqual(player["history_verified_records"], 0)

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
            row["verification"] = build_verification(
                "cricsheet", row["source"],
                json.dumps({"match_id": row["match_id"], "player": "IT20 Player", "format": "IT20"}).encode(),
                "2026-12-25T00:00:00+00:00", row, "IT20 Player",
            )
        data = {"target_match": {"team_1": "Sydney Sixers", "team_2": "Brisbane Heat",
                                 "date": "2026-12-26", "format": "T20"},
                "official_playing_xi": {"status": "pending"},
                "teams": [{"name": "Sydney Sixers", "players": [player]},
                          {"name": "Brisbane Heat", "players": []}]}
        normalize_histories(data)
        self.assertEqual(len(player["recent_matches"]), 10)
        self.assertTrue(all(row["format"] == "IT20" for row in player["recent_matches"]))

    def test_womens_prefixed_t20i_target_filters_non_t20_and_wrong_gender_rows(self):
        player = {"name": "Player", "recent_matches": [
            {"format": "ODI", "gender": "female", "match_id": "odi"},
            {"format": "Test", "gender": "female", "match_id": "test"},
            {"format": "T20I", "gender": "female", "match_id": "w-t20i",
             "date": "2026-12-01", "opponent": "Opponent", "source": "https://cricsheet.org/downloads/all_json.zip",
             "source_name": "Cricsheet T20 archive", "fetched_at": "2026-12-25T00:00:00Z",
             "batting": {"runs": 0}, "bowling": {"status": "did_not_bowl"},
             "verification": build_verification(
                 "cricsheet", "https://cricsheet.org/downloads/all_json.zip",
                 b'{"match_id":"w-t20i"}', "2026-12-25T00:00:00+00:00",
                 {"match_id":"w-t20i", "date":"2026-12-01", "opponent":"Opponent",
                  "format":"T20I", "batting":{"runs":0}, "bowling":{"status":"did_not_bowl"}},
                 "Player",
             )},
            {"format": "T20I", "gender": "male", "match_id": "m-t20i"},
        ]}
        data = {"target_match": {"team_1": "South Africa Women", "team_2": "India Women",
                                 "date": "2026-12-29", "format": "Women's T20I"},
                "official_playing_xi": {"status": "unconfirmed"},
                "teams": [{"name": "South Africa Women", "players": [player]},
                          {"name": "India Women", "players": []}]}
        normalize_histories(data)
        self.assertEqual([row["match_id"] for row in player["recent_matches"]], ["w-t20i"])

    def test_womens_t20i_prefix_is_recognized_as_t20_family(self):
        from enforce_t20_histories import is_t20_family_format
        self.assertTrue(is_t20_family_format("Women's T20I"))
        self.assertTrue(is_t20_family_format("Men's T20"))
        self.assertFalse(is_t20_family_format("Women's ODI"))


if __name__ == "__main__":
    unittest.main()
