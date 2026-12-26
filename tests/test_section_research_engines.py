import unittest

from scripts.section_research_engines import build_status


class SectionResearchAuditTests(unittest.TestCase):
    def source_row(self, record_type, rid, data, sections):
        return {
            "record_id": rid,
            "record_type": record_type,
            "data": data,
            "sections": sections,
            "sources": [{"provider": "test_source", "url": "https://example.org/scorecard/" + rid}],
            "source_providers": ["test_source"],
        }

    def test_missing_sections_are_explicitly_incomplete(self):
        fixture = {"target_match": {"team_1": "A", "team_2": "B",
                    "date": "2026-12-24", "venue": "Ground X"}}
        status = build_status({"records": []}, fixture)
        self.assertFalse(status["complete"])
        self.assertTrue(all(not row["complete"] for row in status["sections"]))

    def test_same_ground_audit_requires_five_independent_matches_per_team(self):
        target = {"team_1": "A", "team_2": "B", "date": "2026-12-24", "venue": "Ground X"}
        records = []
        # Five distinct venue appearances per team. Dates and result data are
        # historical; records include HTTPS provenance in the hub source array.
        for team in ("A", "B"):
            for index in range(5):
                other = "B" if team == "A" else "A"
                records.append(self.source_row("match", f"{team}-{index}", {
                    "date": f"2026-12-{index + 1:02d}", "teams": f"{team} vs {other}",
                    "score": "150/5 vs 145/8", "result": f"{team} won",
                    "venue": "Ground X",
                }, ["same_ground_last_5"]))
        status = build_status({"records": records}, {"target_match": target})
        same_ground = next(row for row in status["sections"]
                           if row["section"] == "same_ground_each_team_last_5")
        self.assertEqual(same_ground["records_by_team"], {"A": 5, "B": 5})
        self.assertTrue(same_ground["complete"])

    def test_team_form_is_checked_for_each_team_not_pooled(self):
        target = {"team_1": "A", "team_2": "B", "date": "2026-12-24", "venue": "Ground X"}
        records = [self.source_row("team_form", f"A-{index}", {
            "date": f"2026-12-{index + 1:02d}", "team": "A", "opponent": "C",
            "score": "150/5", "opponent_score": "145/8", "result": "A won",
        }, ["team_last_5"]) for index in range(5)]
        status = build_status({"records": records}, {"target_match": target})
        form = next(row for row in status["sections"] if row["section"] == "team_form_last_5")
        self.assertEqual(form["records_by_team"], {"A": 5, "B": 0})
        self.assertFalse(form["complete"])


if __name__ == "__main__":
    unittest.main()



class SectionFallbackMappingTests(unittest.TestCase):
    def test_missing_sections_have_targeted_fallback_groups(self):
        from scripts.run_section_research import SECTION_GROUPS
        self.assertIn("match_panels", SECTION_GROUPS["h2h_last_5"])
        self.assertIn("player_histories", SECTION_GROUPS["player_histories"])
        self.assertIn("venue_panels", SECTION_GROUPS["same_ground_each_team_last_5"])
        self.assertIn("squads", SECTION_GROUPS["squads"])
        self.assertIn("official_playing_xi", SECTION_GROUPS["official_playing_xi"])

    def test_fallback_round_limit_is_bounded(self):
        from scripts.run_section_research import MAX_ROUNDS
        self.assertGreaterEqual(MAX_ROUNDS, 1)
        self.assertLessEqual(MAX_ROUNDS, 3)
