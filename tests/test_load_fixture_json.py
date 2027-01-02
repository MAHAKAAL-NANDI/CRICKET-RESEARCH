import importlib.util, json, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
REPO_ROOT=Path(__file__).resolve().parents[1]
LOADER=REPO_ROOT/"scripts"/"load_fixture_json.py"
class FixtureLoaderPersistenceTests(unittest.TestCase):
    def prepare(self,root,fixture,research):
        (root/"scripts").mkdir(parents=True); (root/"data").mkdir(parents=True)
        shutil.copy2(LOADER,root/"scripts"/"load_fixture_json.py")
        shutil.copy2(REPO_ROOT/"scripts"/"update_player_history_ledger.py",root/"scripts"/"update_player_history_ledger.py")
        shutil.copy2(REPO_ROOT/"scripts"/"history_provenance.py",root/"scripts"/"history_provenance.py")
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
        script = REPO_ROOT / "scripts" / "fetch_match_squads.py"
        spec = importlib.util.spec_from_file_location("fetch_match_squads_test", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        old_data, old_fixture = module.DATA, module.FIXTURE
        module.DATA = root / "data" / "research.json"
        module.FIXTURE = root / "data" / "fixture.json"
        fixture = json.loads(module.FIXTURE.read_text(encoding="utf-8"))
        squads = fixture["squads"]
        evidence = {
            "provider": "Cricbuzz",
            "source_url": fixture["squad_source"],
            "page_title": "Fixture-matched test squad page",
            "fetched_at": "2099-12-20T10:00:00+00:00",
            "team_counts": {team: len(players) for team, players in squads.items()},
        }
        try:
            with patch.object(module, "fetch_live_published_squads", return_value=(squads, evidence)):
                module.main()
        finally:
            module.DATA, module.FIXTURE = old_data, old_fixture
        return json.loads((root/"data"/"research.json").read_text(encoding="utf-8"))
    def research(self):
        xi={"status":"confirmed","target_match_key":"Team A|Team B|2099-12-20","source":"https://www.windiescricket.com/match/123","announced_at":"2026-12-20T10:00:00+00:00",
            "teams":{"Team A":[f"A{i}" for i in range(11)],"Team B":[f"B{i}" for i in range(11)]}}
        return {"target_match":{"team_1":"Team A","team_2":"Team B","date":"2099-12-20","time":"20:00 IST","venue":"Ground","format":"T20"},
            "teams":[{"name":team,"players":[{"name":name,"batting":{"runs":33},"bowling":{"wickets":1},"recent_matches":[{"match_id":"m1"}],"history_required_records":1} for name in xi["teams"][team]]} for team in ("Team A","Team B")],
            "h2h_last_5":[{"match_id":"h2h1"}],"venue_last_10_matches":[{"match_id":"v1"}],"team_last_5":{"Team A":[{"match_id":"f1"}]},
            "same_ground_last_5":{"verified":True,"matches":[{"match_id":"sg1"}]},"ground_stats":{"avg_first":155},"official_playing_xi":xi,
            "research_refresh":{"target_match_key":"Team A|Team B|2099-12-20","refreshed_at":"2026-12-20T10:00:00+00:00"},
            "cricsheet_history_checked_at":"2026-12-20T10:00:00+00:00","fenstats_venue_checked_at":"2026-12-20T10:00:00+00:00",
            "cricket_australia_h2h_records_found":20,"fenstats_venue_status":"unavailable","espncricinfo_direct_success_count":0,
            "image_delivery":{"target_match_key":"Team A|Team B|2099-12-20","sent_at":"2026-12-20T10:00:00+00:00"}}


    def test_pending_nzc_match_centre_fixture_can_initialize_before_live_squad_fetch(self):
        match_id = "b8a83ea7-6bb7-44e7-aaf5-1ea15a50faa0"
        source = "https://scoring.nzc.nz/match/" + match_id
        fixture = {
            "target_match": {
                "team_1": "Wellington Blaze", "team_2": "Otago Sparks",
                "date": "2027-01-02", "time": "05:00 IST",
                "local_time": "12:30 NZDT", "local_timezone": "Pacific/Auckland",
                "venue": "Cello Basin Reserve, Wellington", "format": "T20",
                "competition": "Women's Super Smash 2026-27", "nzc_match_id": match_id,
            },
            "squad_source": source,
            "squad_sources": {"Wellington Blaze": source, "Otago Sparks": source},
            "squad_source_status": "pending_exact_fixture_published_squad",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root, fixture, {})
            loaded = self.run_loader(root)
            self.assertEqual([len(team["players"]) for team in loaded["teams"]], [0, 0])
            self.assertEqual(loaded["squad_source"]["status"], "pending_published_squad_fetch")
            self.assertEqual(loaded["target_match"]["nzc_match_id"], match_id)
            self.assertEqual(loaded["selected_fixture"]["source"], source)

    def test_missing_squads_without_explicit_official_nzc_source_still_fail(self):
        fixture = self.fixture()
        fixture["squads"] = {}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root, fixture, {})
            result = subprocess.run(
                ["python", str(root/"scripts"/"load_fixture_json.py")],
                cwd=root, capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("needs at least 11 unique published squad names", result.stderr)

    def test_pending_fixture_xi_cannot_overwrite_verified_research_xi(self):
        fixture=self.fixture()
        fixture["official_playing_xi"]={
            "status":"pending",
            "target_match_key":"Team A|Team B|2099-12-20",
            "target_match_venue":"Ground",
            "target_match_id":"12345",
            "source":None,
            "announced_at":None,
            "teams":{},
        }
        research=self.research()
        research["target_match"]["venue"]="Ground"
        research["target_match"]["cricbuzz_match_id"]="12345"
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.prepare(root,fixture,research)
            first=self.run_loader(root)
            second=self.run_loader(root)
            for loaded in (first,second):
                self.assertEqual(loaded["official_playing_xi"]["status"],"confirmed")
                self.assertEqual(loaded["official_playing_xi"]["teams"],research["official_playing_xi"]["teams"])
                self.assertEqual([len(team["players"]) for team in loaded["teams"]],[11,11])
                self.assertTrue(all(player["recent_matches"] for team in loaded["teams"] for player in team["players"]))

    def test_loader_twice_preserves_research_and_verified_xi(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,self.fixture(),self.research())
            first=self.run_loader(root); second=self.run_loader(root)
            for field in ("h2h_last_5","venue_last_10_matches","team_last_5","same_ground_last_5","ground_stats","research_refresh","cricsheet_history_checked_at","fenstats_venue_checked_at","official_playing_xi","image_delivery"):
                self.assertEqual(second[field],first[field],field)
            for team in second["teams"]:
                self.assertEqual(len(team["players"]),11)
                self.assertEqual(len({p["name"] for p in team["players"]}),11)
                self.assertTrue(all(p["recent_matches"] and p["batting"] and p["bowling"] for p in team["players"]))
    def test_same_fixture_does_not_retain_players_removed_from_current_published_squad(self):
        fixture = self.fixture()
        research = self.research()
        research["official_playing_xi"] = {"status": "unconfirmed"}
        research["squad_source"] = {
            "status": "published_match_squads",
            "fixture_key": "Team A|Team B|2099-12-20",
            "source": fixture["squad_source"],
        }
        research["teams"] = [
            {"name": "Team A", "players": [
                {"name": "A0", "recent_matches": [{"match_id": "keep"}]},
                {"name": "Removed Player", "recent_matches": [{"match_id": "stale"}]},
            ]},
            {"name": "Team B", "players": [
                {"name": "B0", "recent_matches": [{"match_id": "keep"}]},
                {"name": "Old Replacement", "recent_matches": [{"match_id": "stale"}]},
            ]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root, fixture, research)
            loaded = self.run_loader(root)
            for team in loaded["teams"]:
                names = [player["name"] for player in team["players"]]
                self.assertEqual(len(names), 14)
                self.assertNotIn("Removed Player", names)
                self.assertNotIn("Old Replacement", names)
                self.assertTrue(all(name in fixture["squads"][team["name"]] for name in names))
                self.assertTrue(next(p for p in team["players"] if p["name"].endswith("0"))["recent_matches"])

    def test_role_mapping_survives_both_loaders_and_keeps_bryce_unverified(self):
        fixture=self.fixture()
        def verified_role(name, category):
            return {
                "name": name, "role_category": category,
                "role_source_url": f"https://board.example/player/{name}",
                "role_source_name": "Official team player profile",
                "role_verified_at": "2026-12-20T10:00:00+00:00",
            }
        fixture["player_roles"]={
            "Team A":{"Batsman":[verified_role("A0","Batsman")],
                      "All rounder":[verified_role("A1","All rounder")],
                      "Bowler":[verified_role("A2","Bowler")],"Unverified":["A3"]},
            "Team B":{"Batsman":[verified_role("B0","Batsman")],
                      "All rounder":[verified_role("B1","All rounder")],
                      "Bowler":[verified_role("B2","Bowler")]}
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

    def test_wellington_to_sydney_transition_discards_old_squad_histories(self):
        fixture = self.fixture()
        fixture["target_match"].update({
            "team_1": "Sydney Sixers", "team_2": "Adelaide Strikers",
            "date": "2027-01-03", "time": "13:45 IST",
            "venue": "Corroboree Group Manuka Oval, Canberra", "format": "T20",
            "cricbuzz_match_id": "167581",
        })
        fixture["squads"] = {
            "Sydney Sixers": [f"Sixers Player {i}" for i in range(18)],
            "Adelaide Strikers": [f"Strikers Player {i}" for i in range(14)],
        }
        fixture["squad_source"] = "https://www.cricbuzz.com/cricket-match-facts/167581"
        fixture["squad_sources"] = {
            "Sydney Sixers": fixture["squad_source"],
            "Adelaide Strikers": "https://www.adelaidestrikers.com.au/news/squad",
        }
        stale = self.research()
        stale["target_match"] = {
            "team_1": "Wellington Blaze", "team_2": "Otago Sparks",
            "date": "2027-01-02", "time": "05:00 IST",
            "venue": "Cello Basin Reserve, Wellington", "format": "T20",
        }
        stale["teams"] = [
            {"name": team, "players": [{
                "name": f"{team} Old Player", "recent_matches": [{"match_id": "wellington-old"}],
                "batting": {"runs": 44}, "bowling": {"wickets": 1},
            }]} for team in ("Wellington Blaze", "Otago Sparks")
        ]
        stale["player_history_ledger"] = {
            "target_match_key": "wellington blaze|otago sparks|2027-01-02|cello basin reserve, wellington|05:00 ist|t20",
            "published_squad_player_count": 2, "complete": True,
        }
        stale["cricsheet_history_target_key"] = "wellington blaze|otago sparks|2027-01-02|cello basin reserve, wellington|05:00 ist|t20"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.prepare(root, fixture, stale)
            loaded = self.run_loader(root)

        self.assertEqual([team["name"] for team in loaded["teams"]],
                         ["Sydney Sixers", "Adelaide Strikers"])
        expected_names = set(fixture["squads"]["Sydney Sixers"] + fixture["squads"]["Adelaide Strikers"])
        actual_names = {
            player["name"] for team in loaded["teams"] for player in team["players"]
        }
        self.assertEqual(actual_names, expected_names)
        from scripts.fetch_cricsheet_histories import official_xi_players
        selected_for_collection = official_xi_players(
            loaded, False, full_published_squads=True
        )
        self.assertEqual(
            {player["name"] for player in selected_for_collection}, expected_names
        )
        self.assertTrue(all(
            not player["recent_matches"]
            for team in loaded["teams"] for player in team["players"]
        ))
        self.assertNotIn("player_history_ledger", loaded)
        self.assertNotIn("cricsheet_history_target_key", loaded)

    def test_every_six_field_identity_change_clears_old_player_histories(self):
        for field in ("team_1", "team_2", "date", "venue", "time", "format"):
            with self.subTest(changed_field=field), tempfile.TemporaryDirectory() as tmp:
                fixture = self.fixture()
                if field == "team_1":
                    fixture["target_match"]["team_1"] = "Team C"
                    fixture["squads"]["Team C"] = fixture["squads"].pop("Team A")
                elif field == "team_2":
                    fixture["target_match"]["team_2"] = "Team C"
                    fixture["squads"]["Team C"] = fixture["squads"].pop("Team B")
                else:
                    fixture["target_match"][field] = {
                        "date": "2099-12-21", "venue": "Other Ground",
                        "time": "21:00 IST", "format": "ODI",
                    }[field]
                research = self.research()
                root = Path(tmp)
                self.prepare(root, fixture, research)
                loaded = self.run_loader(root)
                self.assertEqual(loaded["target_match"][field], fixture["target_match"][field])
                for team in loaded["teams"]:
                    for player in team["players"]:
                        self.assertEqual(player["recent_matches"], [], (field, player["name"]))
                        self.assertEqual(player["batting"], {}, (field, player["name"]))
                        self.assertEqual(player["bowling"], {}, (field, player["name"]))
                self.assertNotIn("player_history_ledger", loaded)
                self.assertNotIn("cricsheet_history_checked_at", loaded)
                self.assertEqual(loaded["h2h_last_5"], [])
                self.assertEqual(loaded["venue_last_10_matches"], [])

    def test_new_fixture_clears_collector_cache_and_old_research(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); fixture=self.fixture(); fixture["target_match"]["date"]="2099-12-21"; fixture["squad_source"]="https://board.example/new-match"
            self.prepare(root,fixture,self.research()); loaded=self.run_loader(root)
            self.assertEqual(loaded["h2h_last_5"],[]); self.assertEqual(loaded["venue_last_10_matches"],[])
            self.assertEqual(loaded["official_playing_xi"]["status"],"unconfirmed")
            self.assertNotIn("cricsheet_history_checked_at",loaded); self.assertNotIn("fenstats_venue_checked_at",loaded); self.assertNotIn("image_delivery",loaded)
            self.assertNotIn("cricket_australia_h2h_records_found",loaded); self.assertNotIn("fenstats_venue_status",loaded); self.assertNotIn("espncricinfo_direct_success_count",loaded)

    def test_same_fixture_confirmed_xi_updates_squad_status_and_drops_candidate(self):
        fixture=self.fixture()
        fixture["official_playing_xi"]={
            "status":"pending","target_match_key":"Team A|Team B|2099-12-20",
            "target_match_venue":"Ground","target_match_id":"12345",
            "source":None,"announced_at":None,"teams":{}
        }
        research=self.research()
        research["target_match"]["venue"]="Ground"
        research["target_match"]["cricbuzz_match_id"]="12345"
        research["official_playing_xi_candidate"]={"status":"candidate","source":"https://www.cricbuzz.com/example"}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,research)
            loaded=self.run_loader(root)
            self.assertEqual(loaded["official_playing_xi"]["status"],"confirmed")
            self.assertEqual(loaded["squad_source"]["status"],"official_playing_xi")
            self.assertIn("Verified XI",loaded["squad_source"]["note"])
            self.assertNotIn("official_playing_xi_candidate",loaded)
            self.assertEqual([len(team["players"]) for team in loaded["teams"]],[11,11])

    def test_invalid_stored_confirmed_xi_is_downgraded_and_candidate_removed(self):
        fixture=self.fixture()
        research=self.research()
        research["target_match"]["venue"]="Ground"
        research["target_match"]["cricbuzz_match_id"]="12345"
        research["official_playing_xi"]["source"]="https://www.cricbuzz.com/live-cricket-scorecard/12345"
        research["official_playing_xi_candidate"]={"status":"candidate","source":"https://www.cricbuzz.com/example"}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,research)
            loaded=self.run_loader(root)
            self.assertEqual(loaded["official_playing_xi"]["status"],"unconfirmed")
            self.assertIsNone(loaded["official_playing_xi"]["source"])
            self.assertEqual(loaded["squad_source"]["status"],"published_match_squads")
            self.assertNotIn("official_playing_xi_candidate",loaded)
            self.assertEqual([len(team["players"]) for team in loaded["teams"]],[14,14])

    def test_stale_confirmed_xi_fixture_key_is_downgraded(self):
        fixture=self.fixture()
        research=self.research()
        research["official_playing_xi"]["target_match_key"]="Old Team A|Old Team B|2099-12-20"
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.prepare(root,fixture,research)
            loaded=self.run_loader(root)
            self.assertEqual(loaded["official_playing_xi"]["status"],"unconfirmed")
            self.assertEqual(loaded["squad_source"]["status"],"published_match_squads")
            self.assertEqual([len(team["players"]) for team in loaded["teams"]],[14,14])

if __name__=="__main__": unittest.main()
