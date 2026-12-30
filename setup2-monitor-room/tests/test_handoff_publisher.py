import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import scripts.publish_monitor_room_handoff as publisher


def player_history(name, index=0):
    return {
        "name": name, "history_status": "complete_last_10",
        "history_required_records": 10, "history_verified_records": 10,
        "history_checked_at": "2025-12-29T12:00:00Z",
        "history_sources_checked": ["https://www.icc-cricket.com/", "https://www.espncricinfo.com/"],
        "recent_matches": [{
            "match_id": f"{name}-{i}", "date": f"2025-12-{i:02d}",
            "format": "T20", "gender": "male", "source_url": "https://www.espncricinfo.com/",
            "batting": {"runs": 10 + i}, "bowling": {"status": "did_not_bowl"}
        } for i in range(1, 11)]
    }


class HandoffPublisherTests(unittest.TestCase):
    def test_builds_complete_handoff_only_from_validated_full_squad_data(self):
        teams = ("Alpha", "Beta")
        squads = {team: [f"{team} Player {i}" for i in range(15)] for team in teams}
        target = {"team_1":"Alpha", "team_2":"Beta", "date":"2025-12-30",
                  "time":"10:00 IST", "venue":"Ground", "sources":[]}
        research_teams = [
            {"name": team, "players":[player_history(name)
                for i, name in enumerate(squads[team])]}
            for team in teams
        ]
        research = {
            "target_match": target, "teams": research_teams,
            "h2h_last_5":[{"date":f"2025-12-{i:02d}","source":"https://example.com"} for i in range(1,6)],
            "venue_last_10_matches":[{"date":f"2025-11-{i:02d}","source":"https://example.com"} for i in range(1,11)],
            "team_last_5": {team:[{"date":f"2025-12-{i:02d}","source":"https://example.com"} for i in range(1,6)] for team in teams},
            "same_ground_last_5":{"verified":True,"coverage_complete":True,
                "matches":[{"date":"2025-11-01","source":"https://example.com"}],
                "by_team":{team:[{"date":"2025-11-01","source":"https://example.com"}] for team in teams}},
            "ground_stats":{"average_first_innings":150,"average_second_innings":140},
        }
        fixture = {"target_match":dict(target),"squads":squads}
        with patch.object(publisher, "validate_ground_stats", return_value=(True, "")):
            handoff = publisher.build_handoff(research, fixture, "squad_preview")
        self.assertEqual(handoff["report_status"], "complete")
        self.assertEqual(len(handoff["published_squads"]["Alpha"]), 15)
        self.assertEqual(len(handoff["sections"]["team_1_players"]["verified_records"]), 15)
        self.assertTrue(all(section["complete"] for section in handoff["sections"].values()))

    def test_final_xi_handoff_keeps_full_squad_but_filters_history_panel_to_xi(self):
        teams = ("Alpha", "Beta")
        squads = {team: [f"{team} Player {i}" for i in range(15)] for team in teams}
        target = {"team_1":"Alpha", "team_2":"Beta", "date":"2025-12-30",
                  "time":"10:00 IST", "venue":"Ground", "sources":[]}
        research_teams = [
            {"name": team, "players":[{"name": name, "history_status":"verified",
                "recent_matches":[{"match_id":f"{team}-{i}", "source":"https://example.com"}]}
                for i, name in enumerate(squads[team])]}
            for team in teams
        ]
        research = {
            "target_match": target, "teams": research_teams,
            "h2h_last_5":[{"date":f"2025-12-{i:02d}","source":"https://example.com"} for i in range(1,6)],
            "venue_last_10_matches":[{"date":f"2025-11-{i:02d}","source":"https://example.com"} for i in range(1,11)],
            "team_last_5": {team:[{"date":f"2025-12-{i:02d}","source":"https://example.com"} for i in range(1,6)] for team in teams},
            "same_ground_last_5":{"verified":True,"coverage_complete":True,
                "matches":[{"date":"2025-11-01","source":"https://example.com"}],
                "by_team":{team:[{"date":"2025-11-01","source":"https://example.com"}] for team in teams}},
            "ground_stats":{"average_first_innings":150,"average_second_innings":140},
            "official_playing_xi":{
                "status":"confirmed", "target_match_key":"Alpha|Beta|2025-12-30",
                "source":"https://www.icc-cricket.com/matches/123/scorecard",
                "source_type":"official", "announced_at":"2025-12-30T09:05:00Z",
                "observed_at":"2025-12-30T09:10:00Z",
                "teams":{"Alpha":[f"Alpha Player {i}" for i in range(11)],
                         "Beta":[f"Beta Player {i}" for i in range(11)]},
            },
        }
        fixture = {"target_match":dict(target),"squads":squads}
        with patch.object(publisher, "validate_ground_stats", return_value=(True, "")):
            handoff = publisher.build_handoff(research, fixture, "final_xi")
        self.assertEqual(len(handoff["published_squads"]["Alpha"]), 15)
        self.assertEqual(len(handoff["sections"]["team_1_players"]["verified_records"]), 11)
        self.assertEqual(len(handoff["official_playing_xi"]["teams"]["Beta"]), 11)

    def test_rejects_unvalidated_stage(self):
        with self.assertRaises(ValueError):
            publisher.build_handoff({}, {}, "blocked")


if __name__ == "__main__":
    unittest.main()
