import unittest
import subprocess
import sys
from pathlib import Path
from scripts.validate_research_ready import validate_player_history_coverage
from scripts.enforce_t20_histories import normalize_histories
from scripts.fetch_cricket_australia_histories import competitions, is_supported_mens_t20_competition, KNOWN_MENS_T20_COMPETITIONS
from scripts.fetch_espn_player_histories import to_record

class PlayerHistoryCoverageTests(unittest.TestCase):
    def test_official_catalogue_discovers_historical_mens_t20_competitions(self):
        payload={"competitions":[
            {"id":3185,"name":"Big Bash League","gameType":{"name":"T20 Domestic"},"isWomensCompetition":False,"startDateTime":"2023-12-01"},
            {"id":3200,"name":"Queensland T20 Max","gameType":{"name":"T20 Domestic"},"isWomensCompetition":False},
            {"id":3201,"name":"Womens Big Bash League","gameType":{"name":"T20 Domestic"},"isWomensCompetition":True},
            {"id":3202,"name":"Queensland One Day Cup","gameType":{"name":"List A"},"isWomensCompetition":False},
            {"id":3203,"name":"Sheffield Shield","gameType":{"name":"First Class"},"isWomensCompetition":False},
        ]}
        found=competitions(payload)
        self.assertEqual({row["id"] for row in found},{3185,3200,3202,3203})
        self.assertEqual({row["id"]:row["formats"] for row in found}[3202],["LIST A"])
        self.assertEqual({row["id"]:row["formats"] for row in found}[3203],["TEST"])
        self.assertIn("2407", KNOWN_MENS_T20_COMPETITIONS)
        self.assertIn("2673", KNOWN_MENS_T20_COMPETITIONS)
        self.assertIn("3185", KNOWN_MENS_T20_COMPETITIONS)
        self.assertIn("4691", KNOWN_MENS_T20_COMPETITIONS)

    def test_historical_competition_filter_includes_t20_max_and_excludes_womens(self):
        self.assertTrue(is_supported_mens_t20_competition("Queensland T20 Max"))
        self.assertTrue(is_supported_mens_t20_competition("KFC Big Bash League"))
        self.assertFalse(is_supported_mens_t20_competition("Womens Big Bash League"))
        self.assertFalse(is_supported_mens_t20_competition("The Hundred"))
    def player(self, count, status="partial_verified_history"):
        return {
            "name":"Example Player",
            "history_required_records":10,
            "history_status":status,
            "history_checked_at":"2026-12-22T09:00:00+00:00",
            "history_sources_checked":["https://example.com/scorecards"],
            "recent_matches":[{} for _ in range(count)],
        }

    def test_rejects_partial_history_even_when_sources_were_checked(self):
        ok, reason=validate_player_history_coverage(self.player(5))
        self.assertFalse(ok)
        self.assertIn("partial histories block report readiness", reason)

    def test_rejects_zero_records_even_after_sources_were_checked(self):
        ok, reason=validate_player_history_coverage(self.player(0,"no_verified_records_in_checked_sources"))
        self.assertFalse(ok)
        self.assertIn("no verified player-history records", reason)

    def test_accepts_zero_t20_appearances_with_two_independent_audits(self):
        player=self.player(0,"no_prior_appearances_confirmed")
        player["history_sources_checked"]=["Official player profile","Independent career stats"]
        player["history_no_appearances_evidence"]=[
            {"source_url":"https://www.cricket.com.au/players/example","source_name":"Official board",
             "player_name":"Example Player","career_t20_appearances":0,"match_ids":[],
             "finding":"No senior T20 appearances recorded","content_sha256":"a"*64,
             "retrieved_at":"2026-12-29T10:00:00Z"},
            {"source_url":"https://www.espncricinfo.com/cricketers/example","source_name":"Independent archive",
             "player_name":"Example Player","career_t20_appearances":0,"match_ids":[],
             "finding":"No T20 scorecards found; no senior T20 appearances","content_sha256":"b"*64,
             "retrieved_at":"2026-12-29T10:01:00Z"},
        ]
        ok, reason=validate_player_history_coverage(player)
        self.assertTrue(ok, reason)

    def test_rejects_zero_t20_appearances_with_two_same_type_sources(self):
        player=self.player(0,"no_prior_appearances_confirmed")
        player["history_sources_checked"]=["Independent archive A","Independent archive B"]
        player["history_no_appearances_evidence"]=[
            {"source_url":"https://www.espncricinfo.com/cricketers/example","player_name":"Example Player",
             "career_t20_appearances":0,"match_ids":[],"finding":"No T20 appearances recorded",
             "content_sha256":"a"*64,"retrieved_at":"2026-12-29T10:00:00Z"},
            {"source_url":"https://www.cricbuzz.com/profiles/example","player_name":"Example Player",
             "career_t20_appearances":0,"match_ids":[],"finding":"No T20 appearances recorded",
             "content_sha256":"b"*64,"retrieved_at":"2026-12-29T10:01:00Z"},
        ]
        ok, reason=validate_player_history_coverage(player)
        self.assertFalse(ok)
        self.assertIn("distinct official and independent", reason)

    def test_rejects_zero_t20_appearances_with_incomplete_audit(self):
        player=self.player(0,"no_prior_appearances_confirmed")
        player["history_no_appearances_evidence"]=[
            {"source_url":"https://www.cricket.com.au/players/example","player_name":"Example Player",
             "career_t20_appearances":0,"match_ids":[],"finding":"No senior T20 appearances recorded",
             "content_sha256":"a"*64,"retrieved_at":"2026-12-29T10:00:00Z"},
            {"source_url":"https://www.espncricinfo.com/cricketers/example","player_name":"Wrong Person",
             "career_t20_appearances":0,"match_ids":[],"finding":"No senior T20 appearances recorded",
             "content_sha256":"b"*64,"retrieved_at":"2026-12-29T10:01:00Z"},
        ]
        ok, reason=validate_player_history_coverage(player)
        self.assertFalse(ok)
        self.assertIn("does not identify the exact player", reason)

    def test_rejects_empty_history_with_unstructured_no_appearances_claims(self):
        player=self.player(0,"no_prior_appearances_confirmed")
        player["history_no_appearances_evidence"]=[{"source_url":"https://www.cricket.com.au/players/example","source_name":"Official board profile","finding":"No T20 appearances listed"},{"source_url":"https://www.espncricinfo.com/cricketers/example","source_name":"Independent career statistics","finding":"No senior T20 appearances recorded"}]
        ok, reason=validate_player_history_coverage(player)
        self.assertFalse(ok)
        self.assertIn("missing a valid retrieval timestamp", reason)

    def test_rejects_no_prior_appearances_without_source_evidence(self):
        ok, reason=validate_player_history_coverage(self.player(0,"no_prior_appearances_confirmed"))
        self.assertFalse(ok)
        self.assertIn("requires exactly two independent source audits", reason)

    def test_rejects_partial_history_without_source_check(self):
        player=self.player(5)
        player["history_sources_checked"]=[]
        self.assertFalse(validate_player_history_coverage(player)[0])

    def test_rejects_reduced_target_and_inconsistent_full_history(self):
        player=self.player(5)
        player["history_required_records"]=5
        self.assertFalse(validate_player_history_coverage(player)[0])
        player=self.player(10,"partial_verified_history")
        self.assertFalse(validate_player_history_coverage(player)[0])

    def test_rejects_short_career_with_free_text_source_audits(self):
        player=self.player(5,"complete_career_under_10")
        player["history_career_coverage"]={
            "career_t20_appearances":5,
            "verified_match_records":5,
            "coverage_complete":True,
            "evidence":[
                {"source_url":"https://www.cricket.com.au/players/example","source_name":"Official board scorecards","finding":"Career register lists five T20 appearances"},
                {"source_url":"https://www.espncricinfo.com/cricketers/example","source_name":"Independent statistics archive","finding":"Five T20 scorecards found; totals reconcile"},
            ],
        }
        ok, reason=validate_player_history_coverage(player)
        self.assertFalse(ok)
        self.assertIn("missing unique real scorecard identifiers", reason)

    def test_rejects_short_career_when_record_count_does_not_equal_career_total(self):
        player=self.player(5,"complete_career_under_10")
        player["history_career_coverage"]={
            "career_t20_appearances":7,"verified_match_records":5,"coverage_complete":True,
            "evidence":[
                {"source_url":"https://www.cricket.com.au/players/example","source_name":"Official board","finding":"Seven appearances"},
                {"source_url":"https://www.espncricinfo.com/cricketers/example","source_name":"Stats archive","finding":"Seven appearances"},
            ],
        }
        self.assertFalse(validate_player_history_coverage(player)[0])

    def test_rejects_short_career_with_only_one_audit_source(self):
        player=self.player(5,"complete_career_under_10")
        player["history_career_coverage"]={
            "career_t20_appearances":5,"verified_match_records":5,"coverage_complete":True,
            "evidence":[{"source_url":"https://www.cricket.com.au/players/example","source_name":"Official board","finding":"Five appearances"}],
        }
        self.assertFalse(validate_player_history_coverage(player)[0])


    def test_history_format_normalizer_accepts_test_and_list_a(self):
        from scripts.enforce_t20_histories import canonical_history_format
        self.assertEqual(canonical_history_format("First Class"), "FC")
        self.assertEqual(canonical_history_format("Sheffield Shield"), "FC")
        self.assertEqual(canonical_history_format("List A"), "LIST A")
        self.assertEqual(canonical_history_format("One-Day Cup"), "LIST A")
        self.assertEqual(canonical_history_format("One Day"), "")
        self.assertEqual(canonical_history_format("ODI"), "ODI")
        self.assertEqual(canonical_history_format("Test"), "TEST")
        self.assertEqual(canonical_history_format("T20I"), "T20I")
        self.assertEqual(canonical_history_format("T10"), "T10")

    def test_cross_format_validator_accepts_first_class_list_a_and_t10(self):
        from scripts.validate_research_ready import player_history_format_error
        accepted = {"FC", "LIST A", "TEST", "ODI", "T10", "T20", "T20I", "IT20"}
        aliases = {"T20", "T20I", "IT20"}
        for fmt in ("FC", "LIST A", "TEST", "ODI", "T10"):
            self.assertIsNone(player_history_format_error(fmt, "male", "male", accepted, aliases))

    def test_t20_fixture_keeps_verified_multi_format_history_rows(self):
        from scripts.enforce_t20_histories import normalize_histories
        row = {
            "date": "2026-11-14", "match_date": "2026-11-14",
            "fetched_at": "2026-11-15T00:00:00+00:00",
            "opponent": "Tasmania", "competition": "Sheffield Shield",
            "venue": "Sydney", "format": "TEST", "gender": "male",
            "match_id": "ca_fixture_998", "source": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=998",
            "source_url": "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=998",
            "source_name": "Cricket Australia official scorecard",
            "batting": {"runs": 42}, "bowling": {"status": "did_not_bowl"},
        }
        data = {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-01", "format": "T20", "gender": "male"},
            "teams": [{"name": "Team A", "players": [{
                "name": "Example Player", "recent_matches": [row],
                "history_required_records": 10, "history_status": "partial_verified_history",
                "history_sources_checked": ["Cricket Australia official scorecards"],
            }]}, {"name": "Team B", "players": []}],
        }
        normalize_histories(data, full_published_squads=True)
        retained = data["teams"][0]["players"][0]["recent_matches"]
        self.assertEqual(len(retained), 1)
        self.assertEqual(retained[0]["format"], "TEST")

    def test_setup2_full_squad_normalization_preserves_non_xi_histories_after_toss(self):
        key = "Team A|Team B|2026-12-26"
        xi = {team: [f"{team} Player {i}" for i in range(11)] for team in ("Team A", "Team B")}
        teams = []
        for team in ("Team A", "Team B"):
            players = []
            for i in range(12):
                player = self.player(1)
                player["name"] = f"{team} Player {i}"
                player["recent_matches"] = [{
                    "date": "2026-12-01", "opponent": "Opponent", "format": "T20",
                    "gender": "male", "match_id": f"{team}-{i}", "source": "https://example.com/card",
                    "source_name": "Example scorecard source", "match_date": "2026-12-01",
                    "fetched_at": "2026-12-25T00:00:00Z",
                    "batting": {"runs": 10}, "bowling": {"wickets": 0},
                }]
                players.append(player)
            teams.append({"name": team, "players": players})
        data = {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-26", "format": "T20"},
            "official_playing_xi": {"status": "confirmed", "target_match_key": key, "teams": xi},
            "cricsheet_history_target_key": key,
            "teams": teams,
        }
        normalize_histories(data, full_published_squads=True)
        for team in data["teams"]:
            extra = team["players"][11]
            self.assertEqual(len(extra["recent_matches"]), 1)
            self.assertNotEqual(extra["history_status"], "pending_official_xi")

    def test_legacy_normalizer_still_clears_non_xi_players_after_toss(self):
        key = "Team A|Team B|2026-12-26"
        xi = {team: [f"{team} Player {i}" for i in range(11)] for team in ("Team A", "Team B")}
        teams = [{"name": team, "players": [
            {"name": f"{team} Player {i}", "recent_matches": [{"match_id": f"{team}-{i}"}],
             "history_status": "complete_last_10"} for i in range(12)
        ]} for team in ("Team A", "Team B")]
        data = {
            "target_match": {"team_1": "Team A", "team_2": "Team B", "date": "2026-12-26", "format": "T20"},
            "official_playing_xi": {"status": "confirmed", "target_match_key": key, "teams": xi},
            "teams": teams,
        }
        normalize_histories(data)
        self.assertEqual(data["teams"][0]["players"][11]["recent_matches"], [])
        self.assertEqual(data["teams"][0]["players"][11]["history_status"], "pending_official_xi")

    def test_history_normalizer_preserves_only_valid_audited_short_career(self):
        key="Team A|Team B|2026-12-26"
        player=self.player(3,"complete_career_under_10")
        player["recent_matches"]=[
            {"date":f"2026-12-{n:02d}","opponent":f"Opponent {n}","format":"T20","gender":"male",
             "match_id":f"m{n}","source":"https://cricsheet.org/matches/m"+str(n),
             "batting":{"runs":n},"bowling":{"status":"did_not_bowl"}}
            for n in (1,2,3)
        ]
        player["history_career_coverage"]={
            "career_t20_appearances":3,"verified_match_records":3,"coverage_complete":True,
            "evidence":[
                {"source_url":"https://www.cricket.com.au/players/example","player_name":"Example Player",
                 "retrieved_at":"2026-12-25T12:00:00+00:00","content_sha256":"a"*64,
                 "career_t20_appearances":3,"match_ids":["m1","m2","m3"]},
                {"source_url":"https://www.espncricinfo.com/cricketers/example","player_name":"Example Player",
                 "retrieved_at":"2026-12-25T12:05:00+00:00","content_sha256":"b"*64,
                 "career_t20_appearances":3,"match_ids":["m1","m2","m3"]},
            ],
        }
        data={"target_match":{"team_1":"Team A","team_2":"Team B","date":"2026-12-26","format":"T20"},
              "cricsheet_history_target_key":key,
              "teams":[{"name":"Team A","players":[player]}]}
        normalize_histories(data,mark=True,checked="2026-12-25T12:00:00+00:00")
        self.assertEqual(player["history_status"],"complete_career_under_10")
        self.assertTrue(validate_player_history_coverage(player)[0])

    def test_history_normalizer_downgrades_unsubstantiated_short_career(self):
        key="Team A|Team B|2026-12-26"
        player=self.player(3,"complete_career_under_10")
        player["recent_matches"]=[
            {"date":f"2026-12-{n:02d}","opponent":f"Opponent {n}","format":"T20","gender":"male",
             "match_id":f"m{n}","source":"https://cricsheet.org/matches/m"+str(n),
             "batting":{"runs":n},"bowling":{"status":"did_not_bowl"}}
            for n in (1,2,3)
        ]
        player["history_career_coverage"]={"career_t20_appearances":5,"verified_match_records":3,
                                           "coverage_complete":True,"evidence":[]}
        data={"target_match":{"team_1":"Team A","team_2":"Team B","date":"2026-12-26","format":"T20"},
              "cricsheet_history_target_key":key,
              "teams":[{"name":"Team A","players":[player]}]}
        normalize_histories(data,mark=True,checked="2026-12-25T12:00:00+00:00")
        self.assertEqual(player["history_status"],"partial_verified_history")
        self.assertFalse(validate_player_history_coverage(player)[0])


    def test_history_normalizer_preserves_successful_supplement_source_audits(self):
        key="Team A|Team B|2026-12-26"
        player=self.player(10,"complete_last_10")
        player["recent_matches"]=[
            {"date":f"2026-12-{n:02d}","opponent":f"Opponent {n}","format":"T20","gender":"male",
             "match_id":f"m{n}","source":"https://cricsheet.org/matches/m"+str(n),
             "batting":{"runs":n},"bowling":{"status":"did_not_bowl"}}
            for n in range(1,11)
        ]
        player["history_sources_checked"]=[
            "Cricsheet match archives",
            "Cricbuzz player scorecards",
            "Pakistan Cricket Board Top End T20 official scorecards (2024-2025)",
            "Pavilion T20 Max official club archive",
            "BigBallsData scorecards",
        ]
        data={"target_match":{"team_1":"Team A","team_2":"Team B","date":"2026-12-26","format":"T20"},
              "cricsheet_history_target_key":key,
              "cricket_australia_player_history_target_key":key,
              "teams":[{"name":"Team A","players":[player]}]}
        normalize_histories(data,mark=True,checked="2026-12-25T12:00:00+00:00")
        for source in ("Cricbuzz player scorecards",
                       "Pakistan Cricket Board Top End T20 official scorecards (2024-2025)",
                       "Pavilion T20 Max official club archive",
                       "BigBallsData scorecards"):
            self.assertIn(source, player["history_sources_checked"])
        self.assertIn("Cricket Australia official scorecards", player["history_sources_checked"])

    def test_validator_imports_as_package_from_repository_root(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run(
            [sys.executable,"-c","import scripts.validate_research_ready"],
            cwd=root,capture_output=True,text=True,timeout=10
        )
        self.assertEqual(result.returncode,0,result.stderr)


    def test_espncricinfo_canonical_scorecard_domain_is_accepted(self):
        row={
            "date":"10-Dec-2025",
            "scorecard_url":"https://www.espncricinfo.com/series/example-123/team-a-vs-team-b-456/full-scorecard",
            "format":"T20",
            "match":"Team A vs Team B",
            "ground":"Sydney",
            "bat":"25",
            "bowl":"1/20",
        }
        record=to_record(row,"2026-12-26","Example Player","12345")
        self.assertIsNotNone(record)
        self.assertEqual(record["match_id"],"espn_scorecard:456")
        self.assertEqual(record["source"],row["scorecard_url"])

    def test_espncricinfo_domain_check_rejects_untrusted_lookalikes(self):
        row={
            "date":"10-Dec-2025",
            "scorecard_url":"https://www.espncricinfo.com.attacker.example/series/example-123/team-a-vs-team-b-456/full-scorecard",
            "format":"T20",
            "match":"Team A vs Team B",
            "ground":"Sydney",
            "bat":"25",
            "bowl":"1/20",
        }
        self.assertIsNone(to_record(row,"2026-12-26","Example Player","12345"))

    def test_full_squad_normalizer_canonicalizes_explicit_mens_t20_labels_only(self):
        from scripts.enforce_t20_histories import normalize_histories
        data = {
            "target_match": {
                "team_1": "Team A", "team_2": "Team B",
                "date": "2026-12-30", "format": "Men's T20",
            },
            "teams": [{
                "name": "Team A",
                "players": [{
                    "name": "Player One",
                    "recent_matches": [
                        {
                            "date": "2026-12-01", "opponent": "Team X",
                            "format": "Men's T20 Domestic", "gender": "Men",
                            "match_id": "t20-1", "source": "https://example.com/t20-1",
                            "source_name": "Example scorecard source", "match_date": "2026-12-01",
                            "fetched_at": "2026-12-25T00:00:00Z",
                            "batting": {"runs": 10}, "bowling": {"status": "did_not_bowl"},
                        },
                        {
                            "date": "2026-11-30", "opponent": "Team Y",
                            "format": "ODI", "gender": "male",
                            "match_id": "odi-1", "source": "https://example.com/odi-1",
                            "batting": {"runs": 20}, "bowling": {"status": "did_not_bowl"},
                        },
                        {
                            "date": "2026-11-29", "opponent": "Team Z",
                            "format": "T20", "gender": "",
                            "match_id": "unknown-gender", "source": "https://example.com/unknown",
                            "batting": {"runs": 30}, "bowling": {"status": "did_not_bowl"},
                        },
                    ],
                }],
            }],
        }
        normalize_histories(data, full_published_squads=True)
        rows = data["teams"][0]["players"][0]["recent_matches"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["format"], "T20")
        self.assertEqual(rows[0]["gender"], "male")
        self.assertEqual(rows[0]["match_id"], "t20-1")

    def test_all_independent_t20_collectors_accept_prefixed_fixture_format(self):
        from scripts.fetch_cricbuzz_player_histories import is_t20_fixture_format as cricbuzz_t20
        from scripts.fetch_espn_player_histories import is_t20_fixture_format as espn_t20
        from scripts.fetch_pcb_top_end_histories import is_t20_fixture_format as pcb_t20
        for checker in (cricbuzz_t20, espn_t20, pcb_t20):
            self.assertTrue(checker("Men's T20"))
            self.assertTrue(checker("Men's T20I"))
            self.assertFalse(checker("Men's ODI"))
            self.assertFalse(checker("Test"))

if __name__ == "__main__":
    unittest.main()
