import unittest

from scripts.section_research_engines import build_status, _short_career_complete


class SectionResearchAuditTests(unittest.TestCase):
    def source_row(self, record_type, rid, data, sections, player=None):
        return {
            "record_id": rid,
            "record_type": record_type,
            "data": data,
            "sections": sections,
            "player": player,
            "sources": [{"provider": "test_source", "url": "https://example.org/scorecard/" + rid}],
            "source_providers": ["test_source"],
        }

    def target(self):
        return {"team_1": "A", "team_2": "B", "date": "2026-12-24", "venue": "Ground X"}

    def test_missing_sections_are_explicitly_incomplete(self):
        status = build_status({"records": []}, {"target_match": self.target()})
        self.assertFalse(status["complete"])
        self.assertTrue(all(not row["complete"] for row in status["sections"]))

    def test_same_ground_audit_requires_five_completed_matches_per_team(self):
        records = []
        for team in ("A", "B"):
            for index in range(5):
                other = "B" if team == "A" else "A"
                records.append(self.source_row("match", f"{team}-{index}", {
                    "date": f"2026-12-{index + 1:02d}", "teams": f"{team} vs {other}",
                    "score": "150/5 vs 145/8", "result": f"{team} won by 5 runs",
                    "venue": "Ground X", "format": "T20", "gender": "male",
                }, ["same_ground_last_5"]))
        status = build_status({"records": records}, {"target_match": self.target()})
        same_ground = next(row for row in status["sections"]
                           if row["section"] == "same_ground_each_team_last_5")
        self.assertEqual(same_ground["records_by_team"], {"A": 5, "B": 5})
        self.assertTrue(same_ground["complete"])


    def test_same_ground_matches_domestic_franchise_aliases(self):
        records = []
        for index in range(5):
            records.append(self.source_row("match", f"otago-{index}", {
                "date": f"2026-12-{index + 1:02d}",
                "teams": "Otago vs Canterbury",
                "score": "150/5 vs 145/8",
                "result": "Otago won by 5 runs",
                "venue": "Molyneux Park",
                "format": "T20", "gender": "male",
            }, ["same_ground_last_5"]))
        fixture = {"target_match": {
            "team_1": "Otago Volts", "team_2": "Canterbury Kings",
            "date": "2026-12-24", "venue": "Molyneux Park",
        }}
        status = build_status({"records": records}, fixture)
        same = next(row for row in status["sections"]
                    if row["section"] == "same_ground_each_team_last_5")
        self.assertEqual(same["records_by_team"]["Otago Volts"], 5)
        self.assertEqual(same["records_by_team"]["Canterbury Kings"], 5)

    def test_same_ground_uses_shared_eden_park_outer_oval_alias(self):
        records = []
        for index in range(5):
            records.append(self.source_row("match", f"eden-{index}", {
                "date": f"2026-12-{index + 1:02d}", "teams": "A vs C",
                "score": "150/5 vs 145/8", "result": "A won by 5 runs",
                "venue": "Eden Park Outer Oval", "format": "T20", "gender": "male",
            }, ["same_ground_last_5"]))
        fixture = {"target_match": {
            "team_1": "A", "team_2": "B", "date": "2026-12-24",
            "venue": "Kennards Hire Community Oval, Auckland, New Zealand",
        }}
        status = build_status({"records": records}, fixture)
        same = next(row for row in status["sections"]
                    if row["section"] == "same_ground_each_team_last_5")
        self.assertEqual(same["records_by_team"]["A"], 5)
        self.assertEqual(same["records_by_team"]["B"], 0)
        self.assertNotEqual(
            __import__("scripts.section_research_engines", fromlist=["_venue_key"])._venue_key("Eden Park"),
            __import__("scripts.section_research_engines", fromlist=["_venue_key"])._venue_key("Eden Park Outer Oval"),
        )

    def test_same_ground_ignores_rows_without_completed_scorecards(self):
        records = [self.source_row("match", f"A-{index}", {
            "date": f"2026-12-{index + 1:02d}", "teams": "A vs C",
            "score": "150/5 vs —", "result": "A won by 5 runs",
            "venue": "Ground X",
        }, ["same_ground_last_5"]) for index in range(5)]
        status = build_status({"records": records}, {"target_match": self.target()})
        same_ground = next(row for row in status["sections"]
                           if row["section"] == "same_ground_each_team_last_5")
        self.assertEqual(same_ground["records_by_team"]["A"], 0)
        self.assertFalse(same_ground["complete"])

    def test_same_ground_accepts_complete_archive_when_team_has_fewer_than_five(self):
        records = []
        for index in range(4):
            row = self.source_row("match", f"A-{index}", {
                "date": f"2026-12-{index + 1:02d}", "teams": "A vs B",
                "score": "150/5 vs 145/8", "result": "A won by 5 runs",
                "venue": "Ground X", "format": "T20", "gender": "male",
            }, ["same_ground_last_5"])
            row["sources"] = [{"provider": "cricsheet",
                               "url": "https://cricsheet.org/downloads/all_json.zip"}]
            records.append(row)
        row = self.source_row("match", "B-extra", {
            "date": "2026-12-05", "teams": "B vs C",
            "score": "140/4 vs 138/7", "result": "B won by 2 runs",
            "venue": "Ground X", "format": "T20", "gender": "male",
        }, ["same_ground_last_5"])
        row["sources"] = [{"provider": "cricsheet",
                           "url": "https://cricsheet.org/downloads/all_json.zip"}]
        records.append(row)
        status = build_status({
            "records": records,
            "source_registry": {"cricsheet": {"integration": "active"}},
        }, {"target_match": self.target()})
        same_ground = next(row for row in status["sections"]
                           if row["section"] == "same_ground_each_team_last_5")
        self.assertEqual(same_ground["records_by_team"], {"A": 4, "B": 5})
        self.assertTrue(same_ground["complete"])
        self.assertEqual(same_ground["completeness_basis_by_team"]["A"],
                         "complete_cricsheet_archive_contains_fewer_than_five")

    def test_under_five_same_ground_records_do_not_pass_without_archive_evidence(self):
        records = []
        for index in range(4):
            records.append(self.source_row("match", f"A-{index}", {
                "date": f"2026-12-{index + 1:02d}", "teams": "A vs B",
                "score": "150/5 vs 145/8", "result": "A won by 5 runs",
                "venue": "Ground X", "format": "T20", "gender": "male",
            }, ["same_ground_last_5"]))
        status = build_status({"records": records}, {"target_match": self.target()})
        same_ground = next(row for row in status["sections"]
                           if row["section"] == "same_ground_each_team_last_5")
        self.assertEqual(same_ground["records_by_team"], {"A": 4, "B": 4})
        self.assertFalse(same_ground["complete"])

    def test_short_career_accepts_verified_zero_t20_appearances_from_nzc(self):
        profile = {
            "history_status": "no_prior_appearances_confirmed",
            "history_checked_at": "2026-12-26",
            "history_sources_checked": ["NZC official player career archive", "Cricsheet"],
            "history_career_coverage": {
                "career_t20_appearances": 0, "verified_match_records": 0,
                "coverage_complete": True,
                "evidence": [
                    {"source_name": "NZC official player career archive",
                     "source_url": "https://archive.nzc.nz/Players/2335/2335044/2335044.html",
                     "finding": "NZC career profile contains no T20 career or match list."},
                    {"source_name": "Cricsheet men's T20 archive",
                     "source_url": "https://cricsheet.org/downloads/all_json.zip",
                     "finding": "Independent men's T20 archive checked; no appearances found."},
                ],
            },
        }
        self.assertTrue(_short_career_complete(profile, 0))

    def test_short_career_accepts_official_franchise_stats_host(self):
        profile = {
            "history_status": "partial_verified_history",
            "history_checked_at": "2026-12-26",
            "history_sources_checked": ["Sydney Thunder official stats", "Cricsheet"],
            "history_career_coverage": {
                "career_t20_appearances": 2, "verified_match_records": 2,
                "coverage_complete": True,
                "evidence": [
                    {"source_name": "Sydney Thunder official Big Bash career stats",
                     "source_url": "https://www.sydneythunder.com.au/players/CA%3A14599",
                     "finding": "Overall Big Bash Career Stats reports two Matches Played."},
                    {"source_name": "Cricsheet men's T20 archive",
                     "source_url": "https://cricsheet.org/downloads/all_json.zip",
                     "finding": "The archive corroborates a recorded appearance; the official franchise profile establishes the career total."},
                ],
            },
        }
        self.assertTrue(_short_career_complete(profile, 2))

    def test_team_form_is_checked_for_each_team_not_pooled(self):
        records = [self.source_row("team_form", f"A-{index}", {
            "date": f"2026-12-{index + 1:02d}", "team": "A", "opponent": "C",
            "score": "150/5", "opponent_score": "145/8", "result": "A won by 5 runs",
        }, ["team_last_5"]) for index in range(5)]
        status = build_status({"records": records}, {"target_match": self.target()})
        form = next(row for row in status["sections"] if row["section"] == "team_form_last_5")
        self.assertEqual(form["records_by_team"], {"A": 5, "B": 0})
        self.assertFalse(form["complete"])

    def test_player_history_requires_ten_complete_records_for_every_squad_member(self):
        records = [
            self.source_row("squad", "squad-A", {"team": "A", "players": ["A1", "A2"]}, ["squads"]),
            self.source_row("squad", "squad-B", {"team": "B", "players": ["B1"]}, ["squads"]),
        ]
        for player, count in (("A1", 10), ("A2", 9), ("B1", 10)):
            for index in range(count):
                row = self.source_row("player_appearance", f"{player}-{index}", {
                    "date": f"2026-12-{index + 1:02d}", "opponent": "Other",
                    "match_id": f"{player}-match-{index}", "format": "T20",
                    "batting": {"runs": 10}, "bowling": {"overs": "1"},
                }, ["player_histories"], player=player)
                records.append(row)
        status = build_status({"records": records}, {"target_match": self.target()})
        players = next(row for row in status["sections"] if row["section"] == "player_histories")
        self.assertEqual(players["players_by_team"]["A"]["players_with_10_histories"], 1)
        self.assertFalse(players["complete"])

    def test_player_history_passes_only_when_every_squad_member_is_covered(self):
        records = [
            self.source_row("squad", "squad-A", {"team": "A", "players": ["A1"]}, ["squads"]),
            self.source_row("squad", "squad-B", {"team": "B", "players": ["B1"]}, ["squads"]),
        ]
        for player in ("A1", "B1"):
            for index in range(10):
                records.append(self.source_row("player_appearance", f"{player}-{index}", {
                    "date": f"2026-12-{index + 1:02d}", "opponent": "Other",
                    "match_id": f"{player}-match-{index}", "format": "T20",
                    "batting": {"runs": 10}, "bowling": {"overs": "1"},
                }, ["player_histories"], player=player))
        status = build_status({"records": records}, {"target_match": self.target()})
        players = next(row for row in status["sections"] if row["section"] == "player_histories")
        self.assertTrue(players["complete"])

    def test_source_audited_short_career_counts_as_complete(self):
        records = [
            self.source_row("squad", "squad-A", {"team": "A", "players": ["A1"]}, ["squads"]),
            self.source_row("squad", "squad-B", {"team": "B", "players": ["B1"]}, ["squads"]),
            self.source_row("player_profile", "profile-A1", {
                "name": "A1", "history_status": "complete_career_under_10",
                "history_checked_at": "2026-12-20T00:00:00Z",
                "history_sources_checked": ["Cricket Australia", "Cricsheet"],
                "history_career_coverage": {
                    "career_t20_appearances": 3, "verified_match_records": 3,
                    "coverage_complete": True,
                    "evidence": [
                        {"source_name": "Cricket Australia", "source_url": "https://www.cricket.com.au/players/a1", "finding": "Career has three T20 appearances."},
                        {"source_name": "Cricsheet", "source_url": "https://cricsheet.org/players/a1", "finding": "All three appearances matched."},
                    ],
                },
            }, ["player_profiles"]),
        ]
        for index in range(3):
            records.append(self.source_row("player_appearance", f"A1-{index}", {
                "date": f"2026-12-0{index + 1}", "opponent": "Other",
                "match_id": f"A1-match-{index}", "format": "T20",
                "batting": {"runs": 10}, "bowling": {"overs": "1"},
            }, ["player_histories"], player="A1"))
        for index in range(10):
            records.append(self.source_row("player_appearance", f"B1-{index}", {
                "date": f"2026-12-{index + 1:02d}", "opponent": "Other",
                "match_id": f"B1-match-{index}", "format": "T20",
                "batting": {"runs": 10}, "bowling": {"overs": "1"},
            }, ["player_histories"], player="B1"))
        status = build_status({"records": records}, {"target_match": self.target()})
        players = next(row for row in status["sections"] if row["section"] == "player_histories")
        self.assertTrue(players["players_by_team"]["A"]["complete_by_player"]["A1"])
        self.assertTrue(players["complete"])

    def test_official_franchise_career_stats_can_verify_short_career(self):
        from scripts.section_research_engines import _short_career_complete
        profile = {
            "history_status": "partial_verified_history",
            "history_checked_at": "2026-12-26",
            "history_sources_checked": ["Sydney Thunder official career stats", "Cricsheet"],
            "history_career_coverage": {
                "career_t20_appearances": 2, "verified_match_records": 2,
                "coverage_complete": True,
                "evidence": [
                    {"source_name": "Sydney Thunder official Big Bash career stats",
                     "source_url": "https://www.sydneythunder.com.au/players/CA%3A14599",
                     "finding": "Official profile reports two Big Bash matches played."},
                    {"source_name": "Cricsheet men's T20 archive",
                     "source_url": "https://cricsheet.org/downloads/all_json.zip",
                     "finding": "The archive corroborates the 16 Jan 2026 appearance; the second record is from Cricket Australia's official scorecard and the franchise profile reports two matches played."},
                ],
            },
        }
        self.assertTrue(_short_career_complete(profile, 2))

    def test_central_hub_indexes_per_team_same_ground_records(self):
        from scripts.source_hub import build_hub
        row = {
            "date": "2026-12-01", "teams": "A vs C", "score": "150/5 vs 145/8",
            "result": "A won by 5 runs", "venue": "Ground X", "team": "A",
            "opponent": "C", "source": "https://example.org/match/1",
            "format": "T20", "gender": "male",
        }
        hub = build_hub({"same_ground_last_5": {"by_team": {"A": [row]}}})
        matches = [item for item in hub["records"] if item["record_type"] == "match"]
        self.assertEqual(len(matches), 1)
        self.assertIn("same_ground_last_5", matches[0]["sections"])

    def test_venue_audit_matches_ground_name_when_fixture_appends_city_country(self):
        records = []
        for team, opponent in (("A", "C"), ("B", "D")):
            for index in range(5):
                records.append(self.source_row("match", f"{team}-{index}", {
                    "date": f"2026-12-{index + 1:02d}",
                    "teams": f"{team} vs {opponent}",
                    "score": "150/5 vs 145/8",
                    "result": f"{team} won by 5 runs",
                    "venue": "ENGIE Stadium, Sydney" if index else "Sydney Showground Stadium",
                    "format": "T20", "gender": "male",
                }, ["venue_last_10_matches", "same_ground_last_5"]))
        fixture = {"target_match": {
            "team_1": "A", "team_2": "B", "date": "2026-12-24",
            "venue": "ENGIE Stadium, Sydney, Australia",
        }}
        status = build_status({"records": records}, fixture)
        venue = next(row for row in status["sections"] if row["section"] == "venue_last_10")
        same_ground = next(row for row in status["sections"]
                           if row["section"] == "same_ground_each_team_last_5")
        self.assertEqual(venue["records_found"], 10)
        self.assertTrue(venue["complete"])
        self.assertEqual(same_ground["records_by_team"], {"A": 5, "B": 5})
        self.assertTrue(same_ground["complete"])

    def test_venue_audit_rejects_scheduled_or_unscored_matches(self):
        records = [self.source_row("match", f"venue-{index}", {
            "date": f"2026-12-{index + 1:02d}", "teams": "A vs C",
            "score": "150/5 vs —", "result": "scheduled", "venue": "Ground X",
        }, ["venue_last_10_matches"]) for index in range(10)]
        status = build_status({"records": records}, {"target_match": self.target()})
        venue = next(row for row in status["sections"] if row["section"] == "venue_last_10")
        self.assertEqual(venue["records_found"], 0)
        self.assertFalse(venue["complete"])


class SectionEnginePlanTests(unittest.TestCase):
    def test_every_report_section_has_its_own_engine(self):
        from scripts.run_section_research import SECTION_ENGINES
        expected = {
            "h2h_last_5", "team_form_last_5", "venue_last_10",
            "same_ground_each_team_last_5", "squads", "player_histories",
        }
        self.assertEqual(set(SECTION_ENGINES), expected)
        self.assertTrue(all(SECTION_ENGINES[key] for key in expected))
        self.assertNotIn("official_playing_xi", SECTION_ENGINES)
        self.assertLess(list(SECTION_ENGINES).index("squads"), list(SECTION_ENGINES).index("player_histories"))

    def test_full_squad_is_the_data_room_roster_and_xi_is_not_a_gate(self):
        from scripts.section_research_engines import SECTION_CONTRACTS
        keys = {contract[0] for contract in SECTION_CONTRACTS}
        self.assertIn("squads", keys)
        self.assertIn("player_histories", keys)
        self.assertNotIn("official_playing_xi", keys)

    def test_fallback_sources_are_ordered_and_cover_failure_alternatives(self):
        from scripts.run_section_research import SECTION_ENGINES
        self.assertGreaterEqual(len(SECTION_ENGINES["player_histories"]), 5)
        self.assertGreaterEqual(len(SECTION_ENGINES["venue_last_10"]), 3)
        self.assertIn("scripts/fetch_opencricket_research.py",
                      [item[0] for item in SECTION_ENGINES["h2h_last_5"]])

    def test_shared_adapters_are_serially_reusable_across_engines(self):
        from scripts.run_section_research import SECTION_ENGINES
        all_commands = [command for providers in SECTION_ENGINES.values()
                        for command, _timeout in providers]
        self.assertIn("scripts/fetch_cricsheet_histories.py", all_commands)
        self.assertLess(len(set(all_commands)), len(all_commands))


if __name__ == "__main__":
    unittest.main()
