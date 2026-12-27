import json, shutil, subprocess, tempfile, unittest
from pathlib import Path
REPO_ROOT=Path(__file__).resolve().parents[1]
LOADER=REPO_ROOT/"scripts"/"load_fixture_json.py"
class FixtureLoaderPersistenceTests(unittest.TestCase):
    def prepare(self,root,fixture,research):
        (root/"scripts").mkdir(parents=True); (root/"data").mkdir(parents=True)
        shutil.copy2(LOADER,root/"scripts"/"load_fixture_json.py")
        shutil.copy2(REPO_ROOT/"scripts"/"fetch_match_squads.py",root/"scripts"/"fetch_match_squads.py")
        shutil.copy2(REPO_ROOT/"scripts"/"xi_validation.py",root/"scripts"/"xi_validation.py")
        shutil.copy2(REPO_ROOT/"scripts"/"player_name_aliases.py",root/"scripts"/"player_name_aliases.py")
        (root/"data"/"fixture.json").write_text(json.dumps(fixture),encoding="utf-8")
        (root/"data"/"research.json").write_text(json.dumps(research),encoding="utf-8")
    def run_loader(self,root):
        subprocess.run(["python",str(root/"scripts"/"load_fixture_json.py")],check=True,cwd=root,capture_output=True,text=True)
        return json.loads((root/"data"/"research.json").read_text(encoding="utf-8"))
    def fixture(self):
        return {"target_match":{"team_1":"Team A","team_2":"Team B","date":"2099-12-20","time":"20:00 IST","venue":"Ground","format":"T20","cricbuzz_match_id":"12345"},
            "squads":{"Team A":[f"A{i}" for i in range(14)],"Team B":[f"B{i}" for i in range(14)]},"squad_source":"https://board.example/match-preview"}
    def run_squad_loader(self,root):
        subprocess.run(["python",str(root/"scripts"/"fetch_match_squads.py")],check=True,cwd=root,capture_output=True,text=True)
        return json.loads((root/"data"/"research.json").read_text(encoding="utf-8"))
    def research(self):
        xi={"status":"confirmed","target_match_key":"Team A|Team B|2099-12-20","source":"https://www.windiescricket.com/match/123","announced_at":"2026-12-20T10:00:00+00:00",
            "teams":{"Team A":[f"A{i}" for i in range(11)],"Team B":[f"B{i}" for i in range(11)]}}
        return {"target_match":{"team_1":"Team A","team_2":"Team B","date":"2099-12-20","time":"20:00 IST","venue":"Ground"},
            "teams":[{"name":team,"players":[{"name":name,"batting":{"runs":33},"bowling":{"wickets":1},"recent_matches":[{"match_id":"m1"}],"history_required_records":1} for name in xi["teams"][team]]} for team in ("Team A","Team B")],
            "h2h_last_5":[{"match_id":"h2h1"}],"venue_last_10_matches":[{"match_id":"v1"}],"team_last_5":{"Team A":[{"match_id":"f1"}]},
            "same_ground_last_5":{"verified":True,"matches":[{"match_id":"sg1"}]},"ground_stats":{"avg_first":155},"official_playing_xi":xi,
            "research_refresh":{"target_match_key":"Team A|Team B|2099-12-20","refreshed_at":"2026-12-20T10:00:00+00:00"},
            "cricsheet_history_checked_at":"2026-12-20T10:00:00+00:00","fenstats_venue_checked_at":"2026-12-20T10:00:00+00:00",
            "cricket_australia_h2h_records_found":20,"fenstats_venue_status":"unavailable","espncricinfo_direct_success_count":0,
            "image_delivery":{"target_match_key":"Team A|Team B|2099-12-20","sent_at":"2026-12-20T10:00:00+00:00"}}

    def test_missing_published_squads_stays_pending_without_blocking_fixture_load(self):
        fixture=self.fixture()
        fixture.pop("squads")
        fixture.pop("squad_source")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,{})
            loaded=self.run_loader(root)
            self.assertEqual(loaded["target_match"]["team_1"],"Team A")
            self.assertEqual(loaded["squad_source"]["status"],"pending")
            self.assertEqual([len(team["players"]) for team in loaded["teams"]],[0,0])

    def test_same_fixture_missing_squad_source_preserves_existing_player_history(self):
        fixture=self.fixture()
        fixture.pop("squads")
        fixture.pop("squad_source")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,self.research())
            loaded=self.run_loader(root)
            self.assertEqual(loaded["squad_source"]["status"],"pending")
            self.assertEqual([len(team["players"]) for team in loaded["teams"]],[11,11])
            self.assertTrue(all(player["recent_matches"] for team in loaded["teams"] for player in team["players"]))

    def test_loader_twice_preserves_research_and_verified_xi(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,self.fixture(),self.research())
            first=self.run_loader(root); second=self.run_loader(root)
            for field in ("h2h_last_5","venue_last_10_matches","team_last_5","same_ground_last_5","ground_stats","research_refresh","cricsheet_history_checked_at","fenstats_venue_checked_at","official_playing_xi","image_delivery"):
                self.assertEqual(second[field],first[field],field)
            for team in second["teams"]:
                self.assertEqual(len(team["players"]),14)
                self.assertEqual(len({p["name"] for p in team["players"]}),14)
                prior_xi_names=set(self.research()["official_playing_xi"]["teams"][team["name"]])
                for player in team["players"]:
                    if player["name"] in prior_xi_names:
                        self.assertTrue(player["recent_matches"] and player["batting"] and player["bowling"])
                    else:
                        self.assertEqual(player["recent_matches"],[])
    def test_google_verified_squads_feed_published_squad_loader_without_fixture_roster(self):
        fixture=self.fixture()
        fixture.pop("squads")
        fixture.pop("squad_source")
        research=self.research()
        research["google_squad_verification_status"]="complete"
        research["google_verified_squads"]={
            "Team A":[f"A{i}" for i in range(14)],
            "Team B":[f"B{i}" for i in range(14)],
        }
        research["google_verified_squad_sources"]={
            "Team A":{"source_url":"https://www.cricbuzz.com/cricket-match-squads/123","status":"verified_published_squad","fixture_key":"Team A|Team B|2099-12-20|Ground"},
            "Team B":{"source_url":"https://www.cricbuzz.com/cricket-match-squads/123","status":"verified_published_squad","fixture_key":"Team A|Team B|2099-12-20|Ground"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,research)
            loaded=self.run_squad_loader(root)
            self.assertEqual(loaded["squad_source"]["status"],"published_match_squads")
            self.assertEqual([len(team["players"]) for team in loaded["teams"]],[14,14])
            self.assertEqual(loaded["published_squads"]["teams"]["Team A"],[f"A{i}" for i in range(14)])
            self.assertEqual(loaded["published_squads"]["verification"]["Team A"]["status"],"verified_published_squad")

    def test_verified_google_roster_overrides_stale_manual_candidate_roster(self):
        fixture=self.fixture()
        fixture["squads"]={"Team A":[f"OldA{i}" for i in range(11)],"Team B":[f"OldB{i}" for i in range(11)]}
        fixture["squad_source"]="https://www.cricbuzz.com/cricket-match-squads/123"
        research=self.research()
        verified={"Team A":[f"A{i}" for i in range(14)],"Team B":[f"B{i}" for i in range(14)]}
        fixture_key="Team A|Team B|2099-12-20|Ground"
        research["google_squad_verification_status"]="complete"
        research["google_verified_squads"]=verified
        research["google_verified_squad_sources"]={
            team:{"team":team,"fixture_key":fixture_key,"source_url":"https://www.cricbuzz.com/cricket-match-squads/123",
                  "status":"verified_published_squad","verification":{"status":"verified_published_squad"}}
            for team in ("Team A","Team B")
        }
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,research)
            loaded=self.run_squad_loader(root)
            self.assertEqual(loaded["published_squads"]["teams"],verified)
            self.assertEqual([len(team["players"]) for team in loaded["teams"]],[14,14])
            self.assertNotIn("OldA0",{p["name"] for p in loaded["teams"][0]["players"]})

    def test_role_mapping_survives_both_loaders_and_keeps_bryce_unverified(self):
        fixture=self.fixture()
        fixture["player_roles"]={
            "Team A":{"Batsman":["A0"],"All rounder":["A1"],"Bowler":["A2"],"Unverified":["A3"]},
            "Team B":{"Batsman":["B0"],"All rounder":["B1"],"Bowler":["B2"]}
        }
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,self.research())
            loaded=self.run_loader(root)
            loaded=self.run_squad_loader(root)
            players={team["name"]:{p["name"]:p for p in team["players"]} for team in loaded["teams"]}
            self.assertEqual(players["Team A"]["A0"]["role"],"Batsman")
            self.assertEqual(players["Team A"]["A1"]["role"],"All rounder")
            self.assertEqual(players["Team A"]["A2"]["role"],"Bowler")
            self.assertEqual(players["Team A"]["A3"]["role"],"Unverified")
            self.assertFalse(players["Team A"]["A3"]["role_verified"])
            self.assertTrue(players["Team A"]["A0"]["role_verified"])

    def test_icc_match_centre_url_survives_fixture_loading(self):
        fixture = self.fixture()
        icc_url = "https://www.icc-cricket.com/matches/270285/india-vs-sri-lanka"
        fixture["target_match"]["icc_match_url"] = icc_url
        fixture["target_match"]["sources"] = [icc_url]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root, fixture, {})
            loaded = self.run_loader(root)
            self.assertEqual(loaded["target_match"]["icc_match_url"], icc_url)
            self.assertIn(icc_url, loaded["target_match"]["sources"])

    def test_fixture_bound_xi_without_announcement_timestamp_is_rejected(self):
        fixture=self.fixture()
        fixture["official_playing_xi"]={
            "status":"confirmed","target_match_key":"Team A|Team B|2099-12-20",
            "target_match_venue":"Ground","target_match_id":"12345",
            "source":"https://www.bcci.tv/matches/example/scorecard",
            "source_type":"official_live_scorecard","announced_at":None,
            "observed_at":"2026-12-24T08:00:00+00:00",
            "teams":{"Team A":[f"A{i}" for i in range(11)],"Team B":[f"B{i}" for i in range(11)]},
            "verification_method":"Official board scorecard lists both XIs."
        }
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,{})
            loaded=self.run_loader(root)
            self.assertEqual(loaded["official_playing_xi"]["status"],"unconfirmed")
            self.assertEqual([len(team["players"]) for team in loaded["teams"]],[14,14])
            self.assertTrue(all(p["name"] in fixture["squads"][team["name"]] for team in loaded["teams"] for p in team["players"]))
    def test_same_teams_and_date_at_different_venue_clears_old_research(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); fixture=self.fixture()
            fixture["target_match"]["venue"]="Different Ground"
            fixture["squad_source"]="https://board.example/different-ground"
            self.prepare(root,fixture,self.research())
            loaded=self.run_loader(root)
            self.assertEqual(loaded["target_match"]["venue"],"Different Ground")
            self.assertEqual(loaded["h2h_last_5"],[])
            self.assertEqual(loaded["venue_last_10_matches"],[])
            self.assertEqual(loaded["official_playing_xi"]["status"],"unconfirmed")
            self.assertNotIn("cricsheet_history_checked_at",loaded)
            self.assertNotIn("image_delivery",loaded)

    def test_stale_fixture_xi_cannot_override_venue_mismatch(self):
        fixture=self.fixture()
        fixture["target_match"]["venue"]="Different Ground"
        fixture["official_playing_xi"]={
            "status":"confirmed","target_match_key":"Team A|Team B|2099-12-20",
            "target_match_venue":"Ground","target_match_id":"12345",
            "source":"https://www.bcci.tv/matches/example/scorecard",
            "source_type":"official_live_scorecard","announced_at":None,
            "observed_at":"2026-12-24T08:00:00+00:00",
            "teams":{"Team A":[f"A{i}" for i in range(11)],"Team B":[f"B{i}" for i in range(11)]}
        }
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,self.research())
            loaded=self.run_loader(root)
            self.assertEqual(loaded["official_playing_xi"]["status"],"unconfirmed")
            self.assertEqual(loaded["teams"][0]["players"][0]["name"],"A0")
            self.assertEqual(loaded["h2h_last_5"],[])
            self.assertEqual(loaded["venue_last_10_matches"],[])
            self.assertNotIn("image_delivery",loaded)

    def test_new_fixture_clears_collector_cache_and_old_research(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); fixture=self.fixture(); fixture["target_match"]["date"]="2099-12-21"; fixture["squad_source"]="https://board.example/new-match"
            self.prepare(root,fixture,self.research()); loaded=self.run_loader(root)
            self.assertEqual(loaded["h2h_last_5"],[]); self.assertEqual(loaded["venue_last_10_matches"],[])
            self.assertEqual(loaded["official_playing_xi"]["status"],"unconfirmed")
            self.assertNotIn("cricsheet_history_checked_at",loaded); self.assertNotIn("fenstats_venue_checked_at",loaded); self.assertNotIn("image_delivery",loaded)
            self.assertNotIn("cricket_australia_h2h_records_found",loaded); self.assertNotIn("fenstats_venue_status",loaded); self.assertNotIn("espncricinfo_direct_success_count",loaded)

if __name__=="__main__": unittest.main()
