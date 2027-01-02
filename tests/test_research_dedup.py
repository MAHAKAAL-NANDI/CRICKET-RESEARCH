import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
import zipfile
from datetime import datetime, timezone
from unittest.mock import patch
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))

from build_report import unique_recent_matches
from fetch_cricsheet_histories import parse_h2h_match, parse_ground_match, is_t20_match, ground_norm, merge_h2h_rows, build_same_ground_by_team
from fetch_fenstats_venue import apply_filtered_rows, innings_within_t20_limit
from fetch_espncricinfo_statsguru_direct import PlayerSearchParser, find_id_in_meta, stats_guru_name_match, get_rows


class ResearchDedupTests(unittest.TestCase):
    def test_fenstats_venue_merges_wider_window_to_complete_ten_verified_rows(self):
        rows=[]
        for day in range(1,12):
            rows.append({
                "date":f"2025-01-{day:02d}",
                "teams":f"Team {day} vs Opponent {day}",
                "score":f"{150+day}/5 (20.0) vs {140+day}/7 (20.0)",
                "result":f"Team {day} won by {day} runs",
                "venue":"Sydney Cricket Ground",
                "format":"T20", "gender":"male", "gender_evidence":"male",
                "source":"https://fenstats.in/venue/sydney-cricket-ground",
            })
        data={"target_match":{"team_1":"Target A","team_2":"Target B"},"venue_last_10_matches":rows[:9]}
        result=apply_filtered_rows(data,"Sydney Cricket Ground",rows[9:])
        self.assertEqual(len(result),10)
        self.assertNotIn("matches", data["same_ground_last_5"])
        self.assertFalse(data["same_ground_last_5"]["verified"])
        self.assertEqual(data["same_ground_last_5"]["by_team"], {"Target A": [], "Target B": []})
        self.assertEqual(result[0]["date"],"2025-01-11")

    def test_fenstats_only_accepts_first_t20_table_rows_and_caps_innings_at_20_overs(self):
        self.assertTrue(innings_within_t20_limit("165/5 (20.0) vs 160/8 (19.4)"))
        self.assertFalse(innings_within_t20_limit("384 (97.3) vs 567 (133.5)"))
        self.assertFalse(innings_within_t20_limit("170/4 (20.1) vs 160/8 (20.0)"))
        data={"target_match":{"team_1":"Team C","team_2":"Team D"},"venue_last_10_matches":[
            {"date":"2026-01-04","teams":"ENG England vs AUS Australia",
             "score":"384 (97.3) vs 567 (133.5)","result":"Australia won",
             "venue":"Sydney Cricket Ground","format":"T20",
             "source":"https://fenstats.in/venue/sydney-cricket-ground"},
            {"date":"2025-10-25","teams":"Team A vs Team B",
             "score":"250 (50.0) vs 200 (40.0)","result":"Team A won",
             "venue":"Sydney Cricket Ground","format":"T20",
             "source":"https://fenstats.in/venue/sydney-cricket-ground"},
        ]}
        rows=[{"date":"2025-01-03","teams":"Team C vs Team D",
               "score":"300 (50.0) vs 280 (48.0)","result":"Team C won",
               "venue":"Sydney Cricket Ground","format":"T20",
               "source":"https://fenstats.in/venue/sydney-cricket-ground"}]
        result=apply_filtered_rows(data,"Sydney Cricket Ground",rows)
        self.assertEqual(result,[])
        self.assertNotIn("matches", data["same_ground_last_5"])
        self.assertFalse(data["same_ground_last_5"]["verified"])

    def test_archive_filter_accepts_mens_t20_and_rejects_other_formats_and_gender(self):
        self.assertTrue(is_t20_match({"match_type":"T20","gender":"male"}))
        self.assertFalse(is_t20_match({"match_type":"ODI","gender":"male"}))
        self.assertFalse(is_t20_match({"match_type":"T20","gender":"female"}))

    def test_ground_history_accepts_only_mens_target_t20_at_ground(self):
        base_info={
            "dates":["2026-12-10"],
            "teams":["Sydney Sixers","Sydney Thunder"],
            "match_type":"T20",
            "gender":"male",
            "venue":"Sydney Cricket Ground",
            "event":{"name":"BBL"},
            "outcome":{"winner":"Sydney Sixers","by":{"runs":12}},
        }
        payload={"info":base_info,"innings":[
            {"team":"Sydney Sixers","overs":[{"over":0,"deliveries":[{"runs":{"total":5},"extras":{},"wickets":[]} for _ in range(6)]}]},
            {"team":"Sydney Thunder","overs":[{"over":0,"deliveries":[{"runs":{"total":3},"extras":{},"wickets":[]} for _ in range(6)]}]},
        ]}
        self.assertIsNotNone(parse_ground_match(payload,"match.json","archive","2026-12-22","Sydney Cricket Ground"))
        self.assertIsNotNone(parse_ground_match(payload,"match.json","archive","2026-12-22","SCG"))
        self.assertEqual(ground_norm("SCG"),ground_norm("Sydney Cricket Ground, Sydney"))
        self.assertEqual(
            ground_norm("Subrata Roy Sahara Stadium"),
            ground_norm("Maharashtra Cricket Association Stadium, Pune"),
        )
        pune_payload = {
            "info": dict(base_info, venue="Subrata Roy Sahara Stadium"),
            "innings": payload["innings"],
        }
        self.assertIsNotNone(parse_ground_match(
            pune_payload, "pune-ipl.json", "Cricsheet IPL archive",
            "2026-12-22", "Maharashtra Cricket Association Stadium, Pune"
        ))
        self.assertIsNone(parse_ground_match(payload,"match.json","archive","2026-12-22","Sydney Showground"))
        for match_type,gender in (("Test","male"),("ODI","male"),("T20","female")):
            rejected={"info":dict(base_info,match_type=match_type,gender=gender),"innings":payload["innings"]}
            self.assertIsNone(parse_ground_match(rejected,"match.json","archive","2026-12-22","Sydney Cricket Ground"))

    def test_h2h_merge_discards_stored_rows_outside_exact_fixture_pair(self):
        stored = [
            {"date": "2025-09-26", "teams": "India vs Sri Lanka",
             "score": "150/5 (20.0) vs 145/8 (20.0)", "result": "tie",
             "source": "https://cricsheet.org/downloads/all_json.zip", "match_id": "old-1", "gender": "female", "format": "T20"},
            {"date": "2025-08-10", "teams": "South Africa vs India",
             "score": "160/5 (20.0) vs 150/8 (20.0)", "result": "South Africa won",
             "source": "https://example.com/old-target-row", "match_id": "old-2", "gender": "female", "format": "T20"},
        ]
        found = [
            {"date": "2026-06-21", "teams": "India vs South Africa",
             "score": "158/7 (20.0) vs 161/4 (19.1)", "result": "South Africa won",
             "source": "https://cricsheet.org/downloads/all_json.zip", "match_id": "new-1", "gender": "female", "format": "T20"},
        ]
        merged = merge_h2h_rows(stored, found, ["South Africa Women", "India Women"])
        self.assertEqual(len(merged), 2)
        self.assertEqual(
            {row["teams"].casefold().replace(" women", "") for row in merged},
            {"india vs south africa", "south africa vs india"},
        )
        self.assertEqual(merged[0]["match_id"], "new-1")

    def test_player_history_collapses_same_date_opponent_and_merges_missing_stats(self):
        records=[
            {"date":"2026-12-10","opponent":"Dubai Capitals","batting":{"runs":18,"balls":12},"bowling":{},"source":"scorecard-a"},
            {"date":"2026-12-10","opponent":" DUBAI   CAPITALS ","batting":{},"bowling":{"wickets":1,"runs":20},"source":"scorecard-b"},
            {"date":"2026-12-08","opponent":"Sharjah Warriorz","batting":{"runs":4,"balls":5},"bowling":{},"source":"scorecard-c"},
        ]
        result=unique_recent_matches(records)
        self.assertEqual(len(result),2)
        self.assertEqual(result[0]["batting"]["runs"],18)
        self.assertEqual(result[0]["bowling"]["wickets"],1)

    def test_statsguru_batting_and_bowling_tables_are_not_cross_contaminated(self):
        batting_html="""<table><tr><td><table><tr><th>Start Date</th><th>Opposition</th><th>Ground</th><th>Runs</th><th>Balls Faced</th></tr>
        <tr><td>10 Dec 2026</td><td>v Dubai Capitals</td><td>Dubai</td><td>18</td><td>12</td></tr></table></td></tr></table>"""
        rows=get_rows(batting_html,"https://espn.example/batting","batting")
        self.assertEqual(rows[0]["batting"]["runs"],"18")
        self.assertEqual(rows[0]["batting"]["balls"],"12")
        self.assertEqual(rows[0]["bowling"],{})
        no_bowling=get_rows("No records available to match this query","https://espn.example/bowling","bowling")
        self.assertEqual(no_bowling,[])

    def test_statsguru_abbreviated_names_match_only_surname_and_initials(self):
        self.assertTrue(stats_guru_name_match("David Wiese","D Wiese"))
        self.assertTrue(stats_guru_name_match("Faf du Plessis","F du Plessis"))
        self.assertTrue(stats_guru_name_match("Akeal Hosein","AJ Hosein"))
        self.assertFalse(stats_guru_name_match("David Wiese","D Miller"))

    def test_public_metadata_registry_maps_exact_player_name(self):
        rows=[
            {"full_name":"Ibrahim Zadran","name":"Ibrahim Zadran","unique_name":"Ibrahim Zadran","cricinfo_id":121234},
            {"full_name":"Other Player","name":"Other Player","unique_name":"Other Player","cricinfo_id":555},
        ]
        self.assertEqual(find_id_in_meta("ibrahim zadran",rows),"121234")
        self.assertIsNone(find_id_in_meta("Unknown Player",rows))
        alias_rows=[{"full_name":"David Andrew Wiese","name":"D Wiese","unique_name":"D Wiese","cricinfo_id":222}]
        self.assertEqual(find_id_in_meta("David Wiese",alias_rows),"222")

    def test_statsguru_player_search_parser_extracts_exact_profile_id(self):
        parser=PlayerSearchParser()
        parser.feed('<a href="/ci/engine/player/123456.html">Ibrahim Zadran</a>')
        self.assertEqual(parser.anchors,[{"id":"123456","name":"Ibrahim Zadran"}])

    def test_h2h_collector_returns_exact_target_pair_and_sourced_score(self):
        payload={
            "info":{
                "dates":["2026-12-10"],
                "teams":["Gulf Giants","Dubai Capitals"],
                "match_type":"T20",
                "gender":"male",
                "venue":"Dubai International Cricket Stadium",
                "event":{"name":"International League T20"},
                "outcome":{"winner":"Dubai Capitals","by":{"wickets":4}},
            },
            "innings":[
                {"team":"Gulf Giants","overs":[{"over":0,"deliveries":[{"runs":{"total":10},"extras":{},"wickets":[]} for _ in range(6)]}]},
                {"team":"Dubai Capitals","overs":[{"over":0,"deliveries":[{"runs":{"total":2},"extras":{},"wickets":[]} for _ in range(6)]}]},
            ],
        }
        result=parse_h2h_match(payload,"sample.json","All Cricsheet matches (T20 filtered)","2026-12-18",["Gulf Giants","Dubai Capitals"])
        self.assertIsNotNone(result)
        self.assertEqual(result["date"],"2026-12-10")
        self.assertEqual(result["result"],"Dubai Capitals won by 4 wickets")
        self.assertIn("Gulf Giants vs Dubai Capitals",result["teams"])

    def test_h2h_collector_rejects_non_target_fixture(self):
        payload={"info":{"dates":["2026-12-10"],"teams":["Gulf Giants","MI Emirates"]},"innings":[]}
        result=parse_h2h_match(payload,"sample.json","All Cricsheet matches (T20 filtered)","2026-12-18",["Gulf Giants","Dubai Capitals"])
        self.assertIsNone(result)


    def test_h2h_super_over_does_not_overwrite_regulation_scores(self):
        def over_with_runs(total, wickets=0):
            return {"over":0,"deliveries":[
                {"runs":{"total":total},"extras":{},"wickets":(
                    [{"player_out":"Batter","kind":"bowled"}] if wickets else []
                )}
                for _ in range(6)
            ]}
        regulation_india=[{"over":i,"deliveries":[
            {"runs":{"total":(137//120)},"extras":{},"wickets":[]} for _ in range(6)
        ]} for i in range(20)]
        regulation_sri_lanka=[{"over":i,"deliveries":[
            {"runs":{"total":(137//120)},"extras":{},"wickets":[]} for _ in range(6)
        ]} for i in range(20)]
        # Make the synthetic regulation totals exactly 137 each (120 balls).
        for innings_overs in (regulation_india, regulation_sri_lanka):
            flat=[d for over in innings_overs for d in over["deliveries"]]
            for delivery in flat: delivery["runs"]["total"]=1
            flat[0]["runs"]["total"]=18
        payload={
            "info":{
                "dates":["2025-09-26"],
                "teams":["India","Sri Lanka"],
                "match_type":"T20",
                "gender":"male",
                "venue":"Dubai International Cricket Stadium",
                "event":{"name":"Men's T20 Asia Cup"},
                "outcome":{"winner":"India","by":{"runs":0}},
            },
            "innings":[
                {"team":"India","overs":regulation_india},
                {"team":"Sri Lanka","overs":regulation_sri_lanka},
                {"team":"India","super_over":True,"overs":[{"over":0,"deliveries":[
                    {"runs":{"total":3},"extras":{},"wickets":[]}
                ]}]},
                {"team":"Sri Lanka","super_over":True,"overs":[{"over":0,"deliveries":[
                    {"runs":{"total":2},"extras":{},"wickets":[{"player_out":"Batter","kind":"run out"}]}
                ]}]},
            ],
        }
        result=parse_h2h_match(payload,"super-over.json","All Cricsheet matches (T20 filtered)","2026-12-18",["India","Sri Lanka"])
        self.assertIsNotNone(result)
        self.assertEqual(result["score"],"137/0 (20.0) vs 137/0 (20.0)")
        self.assertNotIn("3/0 (0.1)",result["score"])
        self.assertNotIn("2/1 (0.1)",result["score"])

    def test_team_form_parser_ignores_super_over_innings(self):
        from fetch_team_last_5_cricsheet import parse_match
        payload = {
            "info": {
                "dates": ["2025-09-26"],
                "teams": ["India", "Sri Lanka"],
                "match_type": "T20",
                "gender": "male",
                "outcome": {"result": "tie"},
            },
            "innings": [
                {"team": "India", "overs": [{"over": 0, "deliveries": [
                    {"runs": {"total": 4}, "extras": {}, "wickets": []}
                    for _ in range(6)
                ]}]},
                {"team": "Sri Lanka", "overs": [{"over": 0, "deliveries": [
                    {"runs": {"total": 4}, "extras": {}, "wickets": []}
                    for _ in range(6)
                ]}]},
                {"team": "India", "super_over": True, "overs": [{"over": 0, "deliveries": [
                    {"runs": {"total": 3}, "extras": {}, "wickets": []}
                ]}]},
                {"team": "Sri Lanka", "super_over": True, "overs": [{"over": 0, "deliveries": [
                    {"runs": {"total": 2}, "extras": {}, "wickets": [
                        {"player_out": "Batter", "kind": "run out"}
                    ]}
                ]}]},
            ],
        }
        parsed = parse_match(payload)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["scores"]["India"], {"runs": 24, "wickets": 0, "overs": "1.0"})
        self.assertEqual(parsed["scores"]["Sri Lanka"], {"runs": 24, "wickets": 0, "overs": "1.0"})



def _innings(team, runs, super_over=False):
    innings={"team":team,"overs":[{"over":0,"deliveries":[{"runs":{"total":runs},"extras":{},"wickets":[]}]}]}
    if super_over:
        innings["super_over"]=True
    return innings


def _tied_match():
    return {
        "info":{"dates":["2025-09-26"],"teams":["India","Sri Lanka"],"match_type":"T20","gender":"male",
                "venue":"Dubai International Cricket Stadium","outcome":{"result":"tie"}},
        "innings":[_innings("India",150),_innings("Sri Lanka",150),
                   _innings("India",3,True),_innings("Sri Lanka",2,True)],
    }


def _h2h_row(score, match_id="m1", date="2025-09-26", teams="India vs Sri Lanka",
             source="https://cricsheet.org/downloads/all_json.zip"):
    return {"date":date,"teams":teams,"score":score,"result":"tie","match_id":match_id,"source":source}


STALE="3/0 (0.1) vs 2/0 (0.1)"
REGULATION="150/0 (0.1) vs 150/0 (0.1)"


class ForceRefreshWorkflowTests(unittest.TestCase):
    def step(self, script):
        text=(ROOT/".github/workflows/build-report.yml").read_text(encoding="utf-8")
        return next(block for block in text.split("\n      - name: ") if "scripts/"+script in block)

    def test_verified_xi_is_applied_after_scorecard_poll(self):
        workflow=(ROOT/".github/workflows/build-report.yml").read_text(encoding="utf-8")
        poll=workflow.index("name: Poll Cricbuzz live scorecard for confirmed playing XI")
        refresh=workflow.index("name: Check whether full research refresh is due")
        collect=workflow.index("name: Run independent section collectors")
        mark=workflow.index("name: Mark reduced verified T20 history targets for the full published squads")
        apply_xi=workflow.index("name: Apply verified XI only after full published-squad history collection")
        self.assertLess(poll, refresh)
        self.assertLess(collect, mark)
        self.assertLess(mark, apply_xi)

    def test_player_history_supplements_run_for_published_squad_before_verified_xi(self):
        workflow=(ROOT/".github/workflows/build-report.yml").read_text(encoding="utf-8")
        self.assertIn("Run independent section collectors", workflow)
        self.assertIn("if: steps.refresh.outputs.refresh == 'true'", workflow)
        self.assertIn('FULL_PUBLISHED_SQUAD_HISTORY: "true"', workflow)
        runner=(ROOT/"scripts/run_section_collectors.py").read_text(encoding="utf-8")
        for script in ("fetch_cricbuzz_player_histories.py","fetch_espn_player_histories.py",
                       "fetch_espncricinfo_statsguru_direct.py","fetch_opencricket_profiles.py",
                       "fetch_cricket_australia_histories.py","fetch_pcb_top_end_histories.py",
                       "fetch_pavilion_t20_max_histories.py","fetch_bigballsdata_histories.py"):
            self.assertIn(script, runner)
        self.assertNotIn("fetch_tigzig_odi_histories.py", runner)

    def test_force_refresh_flags_are_translated_by_independent_runner(self):
        runner=(ROOT/"scripts/run_section_collectors.py").read_text(encoding="utf-8")
        self.assertIn('env.get("FORCE_REFRESH", "").casefold() == "true"', runner)
        self.assertIn('env["FORCE_HISTORY_REFRESH"] = "1"', runner)
        self.assertIn('env["FORCE_HISTORY_REFRESH"] = "true"', runner)


class CricsheetSameGroundTests(unittest.TestCase):
    def test_each_team_gets_its_own_five_latest_matches_and_opponents(self):
        rows=[
            {"date":f"2025-01-{day:02d}","teams":teams,"score":"150/5 vs 140/8",
             "result":"Team A won by 10 runs","venue":"Ground","format":"T20",
             "source":"https://cricsheet.org/match"}
            for day,teams in enumerate([
                "Team A vs X","Team B vs Y","Team A vs Z","Team B vs Q",
                "Team A vs R","Team B vs S","Team A vs T","Team B vs U",
                "Team A vs V","Team B vs W"],1)
        ]
        by_team=build_same_ground_by_team(rows,["Team A","Team B"])
        self.assertEqual(len(by_team["Team A"]),5)
        self.assertEqual(len(by_team["Team B"]),5)
        self.assertEqual(by_team["Team A"][0]["opponent"],"V")
        self.assertEqual(by_team["Team B"][0]["opponent"],"W")
        self.assertEqual(by_team["Team A"][0]["team"],"Team A")


class CricsheetRefreshRunTests(unittest.TestCase):
    def test_player_history_selection_keeps_full_squad_when_xi_is_verified_in_setup2(self):
        from fetch_cricsheet_histories import official_xi_players
        players=[{"name":f"Player {i}","recent_matches":[]} for i in range(12)]
        data={
            "target_match":{"team_1":"India","team_2":"Sri Lanka","date":"2099-12-20"},
            "official_playing_xi":{"status":"confirmed","target_match_key":"India|Sri Lanka|2099-12-20",
                                   "teams":{"India":[f"Player {i}" for i in range(11)],
                                            "Sri Lanka":[f"Opponent {i}" for i in range(11)]}},
            "teams":[{"name":"India","players":players}],
        }
        full=official_xi_players(data, True, full_published_squads=True)
        final=official_xi_players(data, True, full_published_squads=False)
        self.assertEqual(len(full),12)
        self.assertEqual(len(final),11)
        self.assertEqual([p["name"] for p in official_xi_players(
            {"teams":[{"name":"India","players":[{"name":"Player One","recent_matches":[]}]}]}, False
        )], ["Player One"])
    def run_collector(self, force):
        import fetch_cricsheet_histories as collector
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,"w") as archive:
            archive.writestr("m1.json",json.dumps(_tied_match()))
        data={
            "target_match":{"team_1":"India","team_2":"Sri Lanka","date":"2026-12-22","time":"20:00 IST",
                            "format":"T20","venue":"Dubai International Cricket Stadium"},
            "teams":[],"h2h_last_5":[_h2h_row(STALE)],
            "cricsheet_history_version":16,"cricsheet_history_target_key":"India|Sri Lanka|2026-12-22",
            "cricsheet_history_xi_verified":False,
            "cricsheet_history_checked_at":datetime.now(timezone.utc).isoformat(),
            "cricsheet_archives_checked":1,
        }
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"research.json"
            fixture_path=Path(folder)/"fixture.json"
            path.write_text(json.dumps(data),encoding="utf-8")
            fixture_path.write_text(json.dumps({"target_match":data["target_match"]}),encoding="utf-8")
            with patch.object(collector,"DATA",path), patch.object(collector,"FIXTURE",fixture_path), patch.object(collector,"ARCHIVES",list(collector.ARCHIVES)), patch.object(collector,"fetch_register_rows",return_value=[]), patch.object(collector,"fetch_archive",return_value=buffer.getvalue()) as fetch, patch.dict(os.environ,{"FORCE_HISTORY_REFRESH":force}):
                collector.main()
            return fetch.called, json.loads(path.read_text(encoding="utf-8"))

    def test_stale_fixture_is_rejected_before_player_history_cache_or_archive_access(self):
        import fetch_cricsheet_histories as collector
        stale = {
            "target_match": {
                "team_1": "Wellington Blaze", "team_2": "Otago Sparks",
                "date": "2027-01-02", "venue": "Cello Basin Reserve, Wellington",
                "time": "05:00 IST", "format": "T20",
            },
            "teams": [{"name": "Wellington Blaze", "players": [{
                "name": "Old Player", "recent_matches": [{"match_id": "old-match"}],
            }]}],
            "player_history_ledger": {"complete": True, "published_squad_player_count": 1},
        }
        active = {
            "target_match": {
                "team_1": "Sydney Sixers", "team_2": "Adelaide Strikers",
                "date": "2027-01-03", "venue": "Corroboree Group Manuka Oval, Canberra",
                "time": "13:45 IST", "format": "T20",
            }
        }
        with tempfile.TemporaryDirectory() as folder:
            data_path = Path(folder) / "research.json"
            fixture_path = Path(folder) / "fixture.json"
            original = json.dumps(stale, indent=2).encode("utf-8")
            data_path.write_bytes(original)
            fixture_path.write_text(json.dumps(active), encoding="utf-8")
            with patch.object(collector, "DATA", data_path), patch.object(collector, "FIXTURE", fixture_path), \
                 patch.object(collector, "fetch_archive") as fetch:
                with self.assertRaisesRegex(SystemExit, "team_1 mismatch"):
                    collector.main()
            self.assertFalse(fetch.called)
            self.assertEqual(data_path.read_bytes(), original)

    def test_incomplete_shared_panels_bypass_player_history_cooldown(self):
        fetched,_=self.run_collector("")
        self.assertTrue(fetched)

    def test_force_bypasses_cooldown_and_replaces_stale_rows_in_short_sample(self):
        fetched,data=self.run_collector("1")
        self.assertTrue(fetched)
        self.assertEqual([row["score"] for row in data["h2h_last_5"]],[REGULATION])
        self.assertEqual([row["score"] for row in data["venue_last_10_matches"]],[REGULATION])


class SuperOverAndH2HDedupTests(unittest.TestCase):
    def test_venue_score_ignores_super_over(self):
        row=parse_ground_match(_tied_match(),"m1.json","archive","2026-12-22","Dubai International Cricket Stadium")
        self.assertEqual(row["score"],REGULATION)

    def test_fresh_row_replaces_stale_rows_from_any_source(self):
        stored=[_h2h_row(STALE),_h2h_row(STALE,"",source="https://example.com/card",teams="Sri Lanka vs India")]
        self.assertEqual(merge_h2h_rows(stored,[_h2h_row(REGULATION)]),[_h2h_row(REGULATION)])

    def test_stored_duplicates_collapse_to_the_regulation_score(self):
        stored=[_h2h_row(STALE),_h2h_row(REGULATION)]
        self.assertEqual(merge_h2h_rows(stored,[]),[_h2h_row(REGULATION)])

    def test_same_day_double_header_keeps_both_matches(self):
        found=[_h2h_row(REGULATION,"m1"),_h2h_row("120/4 (20.0) vs 121/3 (18.0)","m2")]
        self.assertEqual(len(merge_h2h_rows([],found)),2)



class DiagnosticLogTests(unittest.TestCase):
    def test_run_logs_regulation_scores_for_h2h_and_venue(self):
        output=io.StringIO()
        with redirect_stdout(output):
            CricsheetRefreshRunTests("run_collector").run_collector("1")
        lines=[line for line in output.getvalue().splitlines() if line.startswith(("[H2H]","[VENUE]"))]
        self.assertEqual(len(lines),2)
        for line in lines:
            self.assertIn("date=2025-09-26 | teams=India vs Sri Lanka",line)
            self.assertIn("regulation score: India 150/0 (0.1); Sri Lanka 150/0 (0.1) | result=tie",line)
            self.assertNotIn("3/0",line)

    def test_stored_rows_are_not_labelled_as_regulation_scores(self):
        from fetch_cricsheet_histories import log_match_rows
        row={"date":"2025-09-26","teams":"India vs Sri Lanka","score":STALE}
        output=io.StringIO()
        with redirect_stdout(output):
            log_match_rows("H2H",[row],[dict(row)])
        self.assertIn("stored score, NOT re-verified in this run",output.getvalue())
        self.assertNotIn("regulation score",output.getvalue())
        self.assertIn("result=not available",output.getvalue())


class CricsheetDownloadFailureTests(unittest.TestCase):
    def run_collector(self, data, **fetch_behaviour):
        import fetch_cricsheet_histories as collector
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"research.json"
            fixture_path=Path(folder)/"fixture.json"
            path.write_text(json.dumps(data),encoding="utf-8")
            fixture_path.write_text(json.dumps({"target_match":data["target_match"]}),encoding="utf-8")
            with patch.object(collector,"DATA",path), patch.object(collector,"FIXTURE",fixture_path), patch.object(collector,"ARCHIVES",list(collector.ARCHIVES)), \
                 patch.object(collector,"fetch_register_rows",return_value=[]), \
                 patch.object(collector,"fetch_archive",**fetch_behaviour) as fetch, \
                 patch.dict(os.environ,{"FORCE_HISTORY_REFRESH":""}), redirect_stdout(io.StringIO()):
                collector.main()
            return fetch.called, json.loads(path.read_text(encoding="utf-8"))

    def data(self, **extra):
        return {"target_match":{"team_1":"India","team_2":"Sri Lanka","date":"2026-12-22","time":"20:00 IST","venue":"Dubai International Cricket Stadium","format":"T20"},"teams":[],
                "cricsheet_history_version":15,
                "cricsheet_history_target_key":"India|Sri Lanka|2026-12-22",**extra}

    def test_failed_download_starts_no_cooldown_and_is_retried(self):
        failure=RuntimeError("non-ZIP response")
        _,saved=self.run_collector(self.data(),side_effect=failure)
        self.assertNotIn("cricsheet_history_checked_at",saved)
        self.assertEqual(saved["cricsheet_archives_checked"],0)
        self.assertTrue(self.run_collector(saved,side_effect=failure)[0])

    def test_earlier_failed_attempt_does_not_hold_a_cooldown(self):
        old=self.data(cricsheet_history_checked_at=datetime.now(timezone.utc).isoformat(),cricsheet_archives_checked=0)
        self.assertTrue(self.run_collector(old,side_effect=RuntimeError("down"))[0])

    def test_archive_without_matches_is_not_a_success(self):
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,"w") as archive:
            archive.writestr("README.txt","empty")
        _,saved=self.run_collector(self.data(),return_value=buffer.getvalue())
        self.assertNotIn("cricsheet_history_checked_at",saved)

    def test_zip_with_only_an_empty_json_object_starts_no_cooldown(self):
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,"w") as archive:
            archive.writestr("empty.json","{}")
        _,saved=self.run_collector(self.data(),return_value=buffer.getvalue())
        self.assertNotIn("cricsheet_history_checked_at",saved)
        self.assertEqual(saved["cricsheet_archives_checked"],0)

    def test_html_response_is_rejected(self):
        import fetch_cricsheet_histories as collector
        class Page(io.BytesIO):
            status=200
            headers={"Content-Type":"text/html"}
        with patch.object(collector.urllib.request,"urlopen",return_value=Page(b"<!DOCTYPE html>")):
            with self.assertRaisesRegex(RuntimeError,"non-ZIP response .HTTP 200, Content-Type text/html"):
                collector.fetch_archive("all_json.zip")

if __name__=="__main__":
    unittest.main()


class TeamFormGenderMetadataTests(unittest.TestCase):
    def test_team_form_rejects_missing_gender_metadata(self):
        from fetch_team_last_5_cricsheet import parse_match
        payload = {
            "info": {
                "dates": ["2026-12-10"],
                "teams": ["India", "Sri Lanka"],
                "match_type": "T20",
                "outcome": {"result": "tie"},
            },
            "innings": [],
        }
        self.assertIsNone(parse_match(payload))

    def test_team_form_rejects_opposite_gender_metadata(self):
        from fetch_team_last_5_cricsheet import parse_match
        payload = {
            "info": {
                "dates": ["2026-12-10"],
                "teams": ["India", "Sri Lanka"],
                "match_type": "T20",
                "gender": "female",
                "outcome": {"result": "tie"},
            },
            "innings": [],
        }
        self.assertIsNone(parse_match(payload))


class CricsheetSuperOverPlayerStatsTests(unittest.TestCase):
    def test_player_figures_exclude_super_over_deliveries(self):
        from fetch_cricsheet_histories import parse_cricsheet_match
        payload = {
            "info": {"dates": ["2026-12-01"], "gender": "male", "match_type": "T20",
                     "teams": ["A", "B"], "players": {"A": ["Player One"], "B": ["Player Two"]}},
            "innings": [
                {"team": "A", "overs": [{"over": 0, "deliveries": [
                    {"batter": "Player One", "bowler": "Player Two", "runs": {"batter": 10, "total": 10}}
                ]}]},
                {"team": "A", "super_over": True, "overs": [{"over": 0, "deliveries": [
                    {"batter": "Player One", "bowler": "Player Two", "runs": {"batter": 2, "total": 2}}
                ]}]},
            ],
        }
        result = parse_cricsheet_match(payload, "match.json", "All Cricsheet matches (target format filtered)",
                                       "2026-12-02", {"player one": "Player One"})
        self.assertEqual(result["player one"]["batting"]["runs"], 10)

if __name__ == "__main__":
    unittest.main()


class OfficialPlayingXIHeadingTests(unittest.TestCase):
    def test_official_page_must_explicitly_label_playing_xi_for_both_teams(self):
        from verify_official_board_xi import page_confirms_playing_xi
        self.assertTrue(page_confirms_playing_xi(
            "India vs Sri Lanka — Playing XI: Player One Player Two", ["India", "Sri Lanka"]))
        self.assertFalse(page_confirms_playing_xi(
            "India vs Sri Lanka — Squad: Player One Player Two", ["India", "Sri Lanka"]))
        self.assertFalse(page_confirms_playing_xi(
            "India Playing XI: Player One Player Two", ["India", "Sri Lanka"]))

if __name__ == "__main__":
    unittest.main()
