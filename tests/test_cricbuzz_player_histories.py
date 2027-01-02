import json
import sys
import unittest
from pathlib import Path

from scripts.history_verification import build_verification, verify_record

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_cricbuzz_player_histories as cricbuzz
from fetch_cricbuzz_player_histories import parse_rows, record_key, ProfileLinkParser, merge_t20_records
from fetch_espn_player_histories import rows_from_html, to_record




def attach_verified_cricbuzz_row(row, player_name, index):
    url = f"https://www.cricbuzz.com/api/mcenter/scorecard/{index}"
    row["source"] = url
    row["source_url"] = url
    row["match_id"] = f"cricbuzz_scorecard:{index}"
    row["player_name"] = player_name
    row["fetched_at"] = "2026-12-29T10:00:00+00:00"
    row["verification"] = build_verification(
        "cricbuzz", url, f'{{"scorecard":{index}}}'.encode(),
        row["fetched_at"], row, player_name,
    )
    valid, reason = verify_record(row, player_name)
    if not valid:
        raise AssertionError("test evidence fixture invalid: " + reason)
    return row


def scorecard_payload(player_name, player_id, series="Men's T20 Cup", *, bowls=True):
    return json.dumps({
        "matchHeader": {
            "matchId": 159243, "matchFormat": "T20", "complete": True,
            "status": "Team A won by 5 runs", "seriesName": series,
            "matchDescription": "T20", "matchStartTimestamp": 1781265600000,
            "team1": {"name": "Team A"}, "team2": {"name": "Team B"},
            "venue": {"name": "County Ground", "timezone": "+00:00"},
        },
        "status": "Team A won by 5 runs",
        "scoreCard": [
            {
                "batTeamDetails": {
                    "batTeamName": "Team A",
                    "batsmenData": [{
                        "batName": player_name, "batId": int(player_id),
                        "runs": 22, "balls": 15, "fours": 2, "sixes": 1,
                        "strikeRate": 146.67, "outDesc": "caught",
                    }],
                },
                "bowlTeamDetails": {"bowlTeamName": "Team B", "bowlersData": []},
            },
            {
                "batTeamDetails": {"batTeamName": "Team B", "batsmenData": []},
                "bowlTeamDetails": {
                    "bowlTeamName": "Team A",
                    "bowlersData": ([{
                        "bowlName": player_name, "bowlerId": int(player_id),
                        "overs": "4.0", "maidens": 0, "runs": 18, "wickets": 1,
                        "economy": 4.5,
                    }] if bowls else []),
                },
            },
        ],
    })

class CricbuzzPlayerHistoryTests(unittest.TestCase):
    def test_history_recovery_counts_only_verified_pre_fixture_t20_family_rows(self):
        rows = []
        for i in range(10):
            row = {
                "date": f"2026-11-{i + 1:02d}", "opponent": f"OP{i}",
                "format": "T20I" if i < 7 else "ODI", "gender": "female",
                "batting": {"runs": 1}, "bowling": {"wickets": 0},
            }
            if i < 7:
                attach_verified_cricbuzz_row(row, "Example Player", i + 1)
            rows.append(row)
        self.assertEqual(cricbuzz.verified_t20_history_count(rows, "2026-12-30", "female"), 7)

    def test_verified_profiles_include_unresolved_fixture_players(self):
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["williambosisto"], ("8487", "bosisto"))
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["matthewgilkes"], ("14495", "matthew-gilkes"))
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["elizmarimarx"], ("52467", "eliz-mari-marx"))
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["kaylareyneke"], ("36727", "kayla-reyneke-c"))


    def test_static_scorecard_summaries_without_retained_bytes_do_not_count(self):
        extra = cricbuzz.KNOWN_EYESCORES_T20_RECORDS["seshnienaidu"]
        self.assertEqual(len(extra), 5)
        self.assertTrue(all(row["format"] == "T20" and row["gender"] == "female" for row in extra))
        existing = [{
            "date": date, "opponent": "Opponent", "format": "T20I", "gender": "female",
            "source": "https://www.cricbuzz.com/profile/test",
            "sources": ["https://www.cricbuzz.com/profile/test"],
            "match_id": "test:" + date, "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 0, "runs": 10, "overs": "2"},
        } for date in [
            "2026-12-29", "2026-09-19", "2026-09-15", "2026-09-13",
            "2026-09-11", "2024-09-20", "2024-09-18", "2024-09-16",
        ]]
        self.assertEqual(merge_t20_records(extra, existing, "female", "2026-12-30"), [])
        self.assertEqual(cricbuzz.verified_t20_history_count(extra + existing, "2026-12-30", "female"), 0)

    def test_batting_parser_keeps_pre_fixture_cross_format_records(self):
        html = """
        <table><thead><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr></thead>
        <tbody>
        <tr><td colspan="8">India tour of New Zealand 2026</td></tr>
        <tr><td>45(19)</td><td>NZ</td><td>T20I</td><td>Wellington</td><td>27 Oct 26</td><td>236.8</td><td>4</td><td>4</td></tr>
        <tr><td>20(22)</td><td>IND</td><td>ODI</td><td>Ahmedabad</td><td>19 Dec 26</td><td>90.9</td><td>0</td><td>1</td></tr>
        <tr><td>4(8)</td><td>NZ</td><td>T20I</td><td>Christchurch</td><td>24 Oct 26</td><td>50</td><td>0</td><td>0</td></tr>
        <tr><td>12(18)</td><td>QLD</td><td>First Class</td><td>Sydney</td><td>03 Dec 26</td><td>66.7</td><td>1</td><td>0</td></tr>
        <tr><td>7(9)</td><td>SA</td><td>List A</td><td>Adelaide</td><td>16 Nov 26</td><td>77.8</td><td>1</td><td>0</td></tr>
        </tbody></table>
        """
        rows = parse_rows(html, "batting", "2026-12-22")
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["batting"]["runs"], 45)
        self.assertEqual({r["format"] for r in rows}, {"T20I", "TEST", "ODI"})
        self.assertEqual(rows[0]["batting"]["balls"], 19)
        self.assertEqual(rows[0]["competition"], "India tour of New Zealand 2026")

    def test_batting_history_parser_retains_individual_scorecard_link(self):
        html = """
        <table><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr>
        <tr>
          <td><a href="/live-cricket-scorecard/167550/syt-vs-prs-17th-match">22(15)</a></td>
          <td>Perth Scorchers</td><td>T20</td><td>Sydney</td><td>30 Dec 26</td>
          <td>146.6</td><td>2</td><td>1</td>
        </tr></table>
        """
        rows = parse_rows(html, "batting", "2027-01-02")
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            rows[0]["scorecard_url"],
            "https://www.cricbuzz.com/live-cricket-scorecard/167550/syt-vs-prs-17th-match",
        )

    def test_dnb_and_bowling_figures_are_preserved(self):
        batting = """
        <table><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr>
        <tr><td>DNB</td><td>NZ</td><td>T20I</td><td>Hamilton</td><td>01 Nov 26</td><td>DNB</td><td>DNB</td><td>DNB</td></tr></table>
        """
        bowling = """
        <table><tr><th>Wickets</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>Economy</th><th>Overs</th><th>Maidens</th></tr>
        <tr><td>1-45</td><td>NZ</td><td>T20I</td><td>Hamilton</td><td>01 Nov 26</td><td>11.2</td><td>4</td><td>0</td></tr></table>
        """
        b = parse_rows(batting, "batting", "2026-12-22")[0]
        w = parse_rows(bowling, "bowling", "2026-12-22")[0]
        self.assertEqual(b["batting"]["status"], "did_not_bat")
        self.assertEqual(w["bowling"]["wickets"], 1)
        self.assertEqual(w["bowling"]["runs"], 45)
        self.assertEqual(w["bowling"]["overs"], "4")

    def test_verified_current_bbl_squad_profile_registry_covers_history_gaps(self):
        from fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS
        expected = {
            "timward", "finnallen", "austinanlezark", "liamblackford",
            "jamieoverton", "marcusbean", "blakemacdonald", "hamishmckenzie",
        }
        self.assertTrue(expected.issubset(KNOWN_PROFILE_LINKS))
        self.assertEqual(KNOWN_PROFILE_LINKS["liamblackford"][0], "1462870")
        self.assertEqual(KNOWN_PROFILE_LINKS["finnallen"][1], "finn-allen-c")
        self.assertEqual(KNOWN_PROFILE_LINKS["jamieoverton"][1], "j-overton")
        self.assertEqual(KNOWN_PROFILE_LINKS["oliverpatterson"], ("1431019", "oli-patterson"))
        self.assertEqual(KNOWN_PROFILE_LINKS["callumvidler"], ("53776", "callum-vidler"))
        self.assertEqual(KNOWN_PROFILE_LINKS["lachlanbangs"], ("23181", "lachlan-bangs"))
        self.assertEqual(KNOWN_PROFILE_LINKS["mitchellperry"], ("15760", "mitchell-perry"))
        expected_current_squad = {
            "calvinharrison", "joelcurtis", "albertesterhuysen",
            "willmalajczuk", "hugoburdon", "aidanoconnor",
        }
        self.assertTrue(expected_current_squad.issubset(KNOWN_PROFILE_LINKS))
        self.assertEqual(KNOWN_PROFILE_LINKS["calvinharrison"], ("18415", "calvin-harrison"))
        self.assertEqual(KNOWN_PROFILE_LINKS["joelcurtis"], ("52502", "joel-curtis"))
        self.assertEqual(KNOWN_PROFILE_LINKS["albertesterhuysen"], ("1462973", "albert-esterhuysen"))
        self.assertEqual(KNOWN_PROFILE_LINKS["willmalajczuk"], ("1462907", "will-malajczuk"))
        self.assertEqual(KNOWN_PROFILE_LINKS["hugoburdon"], ("54210", "hugo-burdon"))
        self.assertEqual(KNOWN_PROFILE_LINKS["aidanoconnor"], ("54836", "aidan-oconnor"))

    def test_verified_womens_squad_profiles_are_seeded_without_google_search(self):
        expected = {
            "antoniahamilton": ("36851", "antonia-hamilton"),
            "meliekerr": ("11855", "melie-kerr-c"),
            "laurawolvaardt": ("11374", "laura-wolvaardt"),
            "annekebosch": ("11918", "anneke-bosch"),
            "tazminbrits": ("13684", "tazmin-brits"),
            "nadinedeklerk": ("12752", "nadine-de-klerk"),
            "anneriedercksen": ("39247", "annerie-dercksen"),
            "sinalojafta": ("11827", "sinalo-jafta"),
            "marizannekapp": ("9182", "marizanne-kapp"),
            "ayabongakhaka": ("11346", "ayabonga-khaka"),
            "yasmeenkhan": ("14537", "yasmeen-khan"),
            "elizmarimarx": ("52467", "eliz-mari-marx"),
            "nonkululekomlaba": ("15470", "nonkululeko-mlaba"),
            "seshnienaidu": ("36718", "seshnie-naidu"),
            "kaylareyneke": ("36727", "kayla-reyneke-c"),
            "tumisekhukhune": ("14033", "tumi-sekhukhune"),
            "chloetryon": ("9192", "chloe-tryon"),
            "fayetunnicliffe": ("14032", "faye-tunnicliffe"),
            "smritimandhana": ("10012", "smriti-mandhana"),
            "shafaliverma": ("14825", "shafali-verma"),
            "jemimahrodrigues": ("13517", "jemimah-rodrigues"),
            "harmanpreetkaur": ("9082", "harmanpreet-kaur"),
            "nikiprasad": ("40773", "niki-prasad-c"),
            "richaghosh": ("16208", "richa-ghosh"),
            "anushkasharma": ("22286", "anushka-sharma"),
            "deeptisharma": ("11098", "deepti-sharma"),
            "premarawat": ("53030", "prema-rawat"),
            "amanjotkaur": ("22226", "amanjot-kaur"),
            "krantigaud": ("1448841", "kranti-gaud"),
            "renukasinghthakur": ("14491", "renuka-singh-thakur"),
            "arundhatireddy": ("13661", "arundhati-reddy"),
            "sayalisatghare": ("40826", "sayali-satghare"),
            "gkamalini": ("1448805", "gunalan-kamalini"),
            "sreecharani": ("41078", "shree-charani"),
            "nandnisharma": ("1448901", "nandani-sharma"),
        }
        for player, profile in expected.items():
            with self.subTest(player=player):
                self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS[player], profile)


    def test_build_report_retries_cricbuzz_after_independent_collectors(self):
        workflow = (ROOT / ".github" / "workflows" / "build-report.yml").read_text(encoding="utf-8")
        collectors = workflow.index("- name: Run independent section collectors")
        retry = workflow.index("- name: Final Cricbuzz recovery pass for every incomplete published-squad history")
        ledger = workflow.index("- name: Refresh fixture-bound player-history ledger after squad/history updates")
        self.assertLess(collectors, retry)
        self.assertLess(retry, ledger)
        retry_block = workflow[retry:ledger]
        self.assertIn('FULL_PUBLISHED_SQUAD_HISTORY: "true"', retry_block)
        self.assertIn("continue-on-error: true", retry_block)
        self.assertIn("python scripts/fetch_cricbuzz_player_histories.py", retry_block)

    def test_fixture_autorun_runs_only_the_slot_whose_fixture_changed(self):
        workflow = (ROOT / ".github" / "workflows" / "fixture-autorun.yml").read_text(encoding="utf-8")
        self.assertIn("git diff --name-only", workflow)
        self.assertIn("data/fixture.json", workflow)
        self.assertIn("data/match2/fixture.json", workflow)
        self.assertIn("needs.detect-changed-slots.outputs.slot1 == 'true'", workflow)
        self.assertIn("needs.detect-changed-slots.outputs.slot2 == 'true'", workflow)

    def test_profile_history_falls_back_to_www_and_fetches_verified_scorecard(self):
        scorecard_url = "/live-cricket-scorecard/159243/calvin-harrison"
        batting = f"""
        <table><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr>
        <tr><td><a href="{scorecard_url}">22(15)</a></td><td>Hampshire</td><td>T20</td><td>County Ground</td><td>12 Jun 26</td><td>146.6</td><td>2</td><td>1</td></tr></table>
        """
        bowling = f"""
        <table><tr><th>Wickets</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>Economy</th><th>Overs</th><th>Maidens</th></tr>
        <tr><td><a href="{scorecard_url}">1-18</a></td><td>Hampshire</td><td>T20</td><td>County Ground</td><td>12 Jun 26</td><td>4.5</td><td>4</td><td>0</td></tr></table>
        """
        api_payload = scorecard_payload("Calvin Harrison", 18415)
        calls = []
        def fetcher(url):
            calls.append(url)
            if url.startswith("https://m.cricbuzz.com/"):
                raise RuntimeError("HTTP 403")
            if "/api/mcenter/scorecard/159243" in url:
                return api_payload
            return batting if url.endswith("/batting") else bowling
        records = cricbuzz.make_profile_records(
            "18415", "calvin-harrison", "Calvin Harrison", "2026-12-30", [],
            target_gender="male", fetcher=fetcher,
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["format"], "T20")
        self.assertEqual(records[0]["batting"]["runs"], 22)
        self.assertEqual(records[0]["bowling"]["wickets"], 1)
        self.assertTrue(cricbuzz.verify_record(records[0], "Calvin Harrison")[0])
        self.assertTrue(all(url.startswith("https://www.cricbuzz.com/") for url in records[0]["sources"]))
        self.assertEqual(len(calls), 5)

    def test_profile_link_parser_removes_role_suffixes(self):
        html = """
        <a href="https://www.cricbuzz.com/profiles/10940/kamindu-mendis">Kamindu Mendis <span>Batting Allrounder</span></a>
        <a href="https://www.cricbuzz.com/profiles/18515/tharindu-ratnayake">Tharindu Ratnayake Bowling Allrounder</a>
        """
        parser = ProfileLinkParser()
        parser.feed(html)
        self.assertEqual(parser.links[0][0], "Kamindu Mendis")
        self.assertEqual(parser.links[1][0], "Tharindu Ratnayake")


    def test_espn_profile_table_parser_preserves_scorecard_link_and_columns(self):
        html = """
        <table>
          <thead><tr><th>Match</th><th>Bat</th><th>Bowl</th><th>Date</th><th>Ground</th><th>Format</th></tr></thead>
          <tbody><tr>
            <td><a href="https://www.cricinfo.com/series/sheffield-shield-2026-27-1544841/new-south-wales-vs-tasmania-2nd-match-1544865/full-scorecard">NSW vs Tasmania</a></td>
            <td>8*</td><td>3/36 &amp; 0/75</td><td>07-Oct-2026</td>
            <td><a href="https://www.cricinfo.com/cricket-grounds/sydney-cricket-ground-56544">Sydney</a></td>
            <td><a href="https://www.cricinfo.com/series/sheffield-shield-2026-27-1544841/new-south-wales-vs-tasmania-2nd-match-1544865/full-scorecard">FC</a></td>
          </tr></tbody>
        </table>
        """
        rows = rows_from_html(html)
        self.assertEqual(len(rows), 1)
        self.assertIn("1544865", rows[0]["scorecard_url"])
        self.assertEqual(rows[0]["bowl"], "3/36 & 0/75")

    def test_espn_row_conversion_keeps_only_verified_pre_fixture_scorecards(self):
        row = {
            "match": "NSW vs Tasmania", "bat": "8*", "bowl": "3/36 & 0/75",
            "date": "07-Oct-2026", "ground": "Sydney", "format": "FC",
            "scorecard_url": "https://www.cricinfo.com/series/sheffield-shield-2026-27-1544841/new-south-wales-vs-tasmania-2nd-match-1544865/full-scorecard",
        }
        record = to_record(row, "2026-12-26", "Bryce Jackson", "1337529")
        self.assertEqual(record["format"], "TEST")
        self.assertEqual(record["match_id"], "espn_scorecard:1544865")
        self.assertEqual(record["batting"]["runs"], 8)
        self.assertEqual(record["bowling"]["wickets"], 3)
        self.assertEqual(record["bowling"]["runs"], 111)
        self.assertEqual(record["source"], row["scorecard_url"])
        row["date"] = "27-Dec-2026"
        self.assertIsNone(to_record(row, "2026-12-26", "Bryce Jackson", "1337529"))

    def test_cricbuzz_verified_scorecard_replaces_cricsheet_duplicate_bundle(self):
        fetched_at = "2026-12-29T10:00:00+00:00"
        cricsheet = {
            "date": "2026-12-30", "opponent": "Perth Scorchers", "format": "T20",
            "gender": "male", "venue": "ENGIE Stadium", "match_id": "1545514",
            "source": "https://cricsheet.org/downloads/all_json.zip",
            "source_url": "https://cricsheet.org/downloads/all_json.zip",
            "source_name": "Cricsheet T20 archive", "fetched_at": fetched_at,
            "batting": {"runs": 19}, "bowling": {"wickets": 1},
        }
        cricsheet["verification"] = build_verification(
            "cricsheet", cricsheet["source"], b'{"match_id":"1545514"}',
            fetched_at, cricsheet, "Hugo Burdon",
        )
        cricbuzz_row = {
            "date": "2026-12-30", "opponent": "Perth Scorchers", "format": "T20",
            "gender": "male", "venue": "ENGIE Stadium",
            "match_id": "cricbuzz_scorecard:167550",
            "source": "https://www.cricbuzz.com/api/mcenter/scorecard/167550",
            "source_url": "https://www.cricbuzz.com/api/mcenter/scorecard/167550",
            "source_name": "Cricbuzz scorecard", "fetched_at": fetched_at,
            "batting": {"runs": 19}, "bowling": {"wickets": 1},
        }
        cricbuzz_row["verification"] = build_verification(
            "cricbuzz", cricbuzz_row["source"], b'{"matchId":167550}',
            fetched_at, cricbuzz_row, "Hugo Burdon",
        )
        merged = cricbuzz.merge_t20_records([cricbuzz_row], [cricsheet], "male", "2027-01-02")
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["match_id"], "cricbuzz_scorecard:167550")
        self.assertTrue(verify_record(merged[0], "Hugo Burdon")[0])

    def test_history_merge_selects_ten_t20_family_rows_before_cross_format_cap(self):
        rows = []
        for i in range(1, 13):
            row = {"date": f"2026-{i:02d}-01", "opponent": f"OP{i}", "format": "T20",
                   "gender": "male", "venue": "Ground", "batting": {"runs": 1},
                   "bowling": {"wickets": 0}}
            attach_verified_cricbuzz_row(row, "Test Player", i)
            rows.append(row)
        rows.extend([
            {"date": "2026-12-20", "opponent": "ODI", "format": "ODI", "venue": "Ground",
             "source": "https://example.com/odi", "match_id": "odi-1",
             "batting": {"runs": 2}, "bowling": {"wickets": 0}},
            {"date": "2026-12-19", "opponent": "Test", "format": "TEST", "venue": "Ground",
             "source": "https://example.com/test", "match_id": "test-1",
             "batting": {"runs": 3}, "bowling": {"wickets": 0}},
        ])
        selected = merge_t20_records(rows, [])
        self.assertEqual(len(selected), 10)
        self.assertTrue(all(row["format"] in {"T20", "T20I", "IT20"} for row in selected))
        self.assertEqual(selected[0]["date"], "2026-12-01")

    def test_verified_xi_does_not_narrow_setup2_cricbuzz_collection(self):
        team = {"name": "Team A", "players": [{"name": f"Player {i}"} for i in range(12)]}
        xi = {"Team A": [f"Player {i}" for i in range(11)]}
        full = cricbuzz.collection_player_names(team, True, xi, full_published_squads=True)
        final = cricbuzz.collection_player_names(team, True, xi, full_published_squads=False)
        self.assertEqual(len(full), 12)
        self.assertEqual(len(final), 11)
        self.assertNotIn(cricbuzz.profile_norm("Player 11"), final)

    def test_record_key_is_stable(self):
        a = {"date": "2026-11-01", "opponent": "NZ", "format": "T20I", "venue": "Hamilton"}
        b = {"date": "2026-11-01", "opponent": "nz", "format": "T20I", "venue": "Hamilton"}
        self.assertEqual(record_key(a), record_key(b))


    def test_empty_all_matches_pages_are_not_treated_as_success(self):
        original = cricbuzz.fetch
        try:
            cricbuzz.fetch = lambda _url: "<html>No batting data available</html>"
            with self.assertRaisesRegex(RuntimeError, "no usable scorecard rows"):
                cricbuzz.make_profile_records(
                    "18415", "calvin-harrison", "Calvin Harrison", "2026-12-30", []
                )
        finally:
            cricbuzz.fetch = original

    def test_career_profile_parser_reads_t20_matches_total(self):
        html = """
        <html><h1>Calvin Harrison</h1>
        <table>
          <tr><th>Test</th><th>ODI</th><th>T20</th><th>IPL</th></tr>
          <tr><td>Matches</td><td>0</td><td>63</td><td>0</td></tr>
        </table></html>
        """
        total, url, raw = cricbuzz.fetch_profile_career_total(
            "18415", "calvin-harrison", "Calvin Harrison",
            fetcher=lambda _url: html,
        )
        self.assertEqual(total, 63)
        self.assertEqual(url, "https://www.cricbuzz.com/profiles/18415/calvin-harrison")
        self.assertIn(b"Calvin Harrison", raw)

    def test_profile_records_preserve_womens_target_gender(self):
        scorecard_url = "/live-cricket-scorecard/159243/sample-player"
        batting = f"""
        <table><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr>
        <tr><td><a href="{scorecard_url}">20(15)</a></td><td>IND</td><td>T20I</td><td>Potchefstroom</td><td>10 Dec 26</td><td>133.3</td><td>2</td><td>1</td></tr></table>
        """
        bowling = """
        <table><tr><th>Wickets</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>Economy</th><th>Overs</th><th>Maidens</th></tr></table>
        """
        api_payload = scorecard_payload("Sample Player", 123, "Women's T20 Cup", bowls=False)
        def fetcher(url):
            if "/api/mcenter/scorecard/159243" in url:
                return api_payload
            return batting if url.endswith("/batting") else bowling
        records = cricbuzz.make_profile_records(
            "123", "sample-player", "Sample Player", "2026-12-28", [],
            "female", fetcher=fetcher,
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["gender"], "female")
        self.assertEqual(records[0]["format"], "T20")
        self.assertTrue(cricbuzz.verify_record(records[0], "Sample Player")[0])

if __name__ == "__main__":
    unittest.main()
