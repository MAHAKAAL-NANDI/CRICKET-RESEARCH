import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_cricbuzz_player_histories as cricbuzz
from fetch_cricbuzz_player_histories import parse_rows, record_key, ProfileLinkParser, merge_t20_records
from fetch_espn_player_histories import rows_from_html, to_record


class CricbuzzPlayerHistoryTests(unittest.TestCase):
    def test_history_recovery_counts_only_verified_pre_fixture_t20_family_rows(self):
        rows = []
        for i in range(10):
            rows.append({
                "date": f"2026-11-{i + 1:02d}", "opponent": f"OP{i}",
                "format": "T20I" if i < 7 else "ODI", "gender": "female",
                "source": "https://example.com/card", "match_id": f"match-{i}",
                "batting": {"runs": 1}, "bowling": {"wickets": 0},
            })
        self.assertEqual(cricbuzz.verified_t20_history_count(rows, "2026-12-30", "female"), 7)

    def test_fixture_bound_squad_url_is_recovered_only_for_exact_fixture(self):
        data = {"target_match": {
            "team_1": "Sydney Sixers", "team_2": "Adelaide Strikers",
            "date": "2027-01-03", "cricbuzz_match_id": "167581",
            "cricbuzz_match_url": "",
        }}
        fixture = {"target_match": {
            "team_1": "Sydney Sixers", "team_2": "Adelaide Strikers",
            "date": "2027-01-03", "cricbuzz_match_id": "167581",
            "cricbuzz_squad_url": "https://www.cricbuzz.com/cricket-match-squads/167581/sys-vs-ads",
        }}
        with tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8") as handle:
            json.dump(fixture, handle)
            handle.flush()
            squad_url, scorecard_url = cricbuzz.fixture_bound_cricbuzz_urls(data, handle.name)
            self.assertEqual(squad_url, fixture["target_match"]["cricbuzz_squad_url"])
            self.assertEqual(scorecard_url, "")
            fixture["target_match"]["team_2"] = "Different Opponent"
            handle.seek(0)
            handle.truncate()
            json.dump(fixture, handle)
            handle.flush()
            self.assertEqual(cricbuzz.fixture_bound_cricbuzz_urls(data, handle.name), ("", ""))

    def test_riley_kingsell_exact_cricbuzz_profile_is_available_for_fixture_recovery(self):
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["rileykingsell"], ("1431003", "riley-kingsell"))

    def test_verified_profiles_include_unresolved_fixture_players(self):
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["williambosisto"], ("8487", "bosisto"))
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["matthewgilkes"], ("14495", "matthew-gilkes"))
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["elizmarimarx"], ("52467", "eliz-mari-marx"))
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["kaylareyneke"], ("36727", "kayla-reyneke-c"))


    def test_seshnie_domestic_t20_scorecards_complete_latest_ten_history(self):
        extra = cricbuzz.KNOWN_EYESCORES_T20_RECORDS["seshnienaidu"]
        self.assertEqual(len(extra), 5)
        self.assertTrue(all(row["format"] == "T20" and row["gender"] == "female" for row in extra))
        self.assertTrue(all(row["match_id"] and row["source"].startswith("https://") for row in extra))
        existing_dates = [
            "2026-12-29", "2026-09-19", "2026-09-15", "2026-09-13",
            "2026-09-11", "2024-09-20", "2024-09-18", "2024-09-16",
        ]
        existing = [{
            "date": date, "opponent": "Opponent", "format": "T20I", "gender": "female",
            "source": "https://www.cricbuzz.com/profile/test", "sources": ["https://www.cricbuzz.com/profile/test"],
            "match_id": "test:" + date, "batting": {"status": "did_not_bat"},
            "bowling": {"wickets": 0, "runs": 10, "overs": "2"},
        } for date in existing_dates]
        merged = merge_t20_records(extra, existing, "female", "2026-12-30")
        self.assertEqual(len(merged), 10)
        self.assertEqual(merged[0]["date"], "2026-12-29")
        self.assertEqual(merged[1]["date"], "2026-11-29")
        self.assertEqual(merged[2]["date"], "2026-11-22")
        self.assertEqual(merged[-1]["date"], "2026-08-09")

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
        <tr><td>8(10)</td><td>NZ</td><td>One Day</td><td>Hamilton</td><td>15 Nov 26</td><td>80.0</td><td>1</td><td>0</td></tr>
        </tbody></table>
        """
        rows = parse_rows(html, "batting", "2026-12-22")
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]["batting"]["runs"], 45)
        self.assertEqual({r["format"] for r in rows}, {"T20I", "FC", "LIST A", "ODI"})
        self.assertEqual(rows[0]["batting"]["balls"], 19)
        self.assertEqual(rows[0]["competition"], "India tour of New Zealand 2026")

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

    def test_profile_history_falls_back_to_www_when_mobile_is_blocked(self):
        batting = """
        <table><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr>
        <tr><td>22(15)</td><td>Hampshire</td><td>T20</td><td>County Ground</td><td>12 Jun 26</td><td>146.6</td><td>2</td><td>1</td></tr></table>
        """
        bowling = """
        <table><tr><th>Wickets</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>Economy</th><th>Overs</th><th>Maidens</th></tr>
        <tr><td>1-18</td><td>Hampshire</td><td>T20</td><td>County Ground</td><td>12 Jun 26</td><td>4.5</td><td>4</td><td>0</td></tr></table>
        """
        calls = []
        def fetcher(url):
            calls.append(url)
            if url.startswith("https://m.cricbuzz.com/"):
                raise RuntimeError("HTTP 403")
            return batting if url.endswith("/batting") else bowling
        records = cricbuzz.make_profile_records(
            "18415", "calvin-harrison", "Calvin Harrison", "2026-12-30", [],
            target_gender="male", fetcher=fetcher,
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["format"], "T20")
        self.assertEqual(records[0]["batting"]["runs"], 22)
        self.assertEqual(records[0]["bowling"]["wickets"], 1)
        self.assertTrue(all(url.startswith("https://www.cricbuzz.com/") for url in records[0]["sources"]))
        self.assertEqual(len(calls), 4)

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

    def test_history_merge_selects_ten_t20_family_rows_before_cross_format_cap(self):
        rows = []
        for i in range(1, 13):
            rows.append({"date": f"2026-{i:02d}-01", "opponent": f"OP{i}", "format": "T20",
                         "venue": "Ground", "source": "https://example.com/card",
                         "match_id": f"t20-{i}", "batting": {"runs": 1},
                         "bowling": {"wickets": 0}})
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

    def test_profile_records_preserve_womens_target_gender(self):
        html = """
        <table><tr><th>Score</th><th>OPPN.</th><th>Format</th><th>Venue</th><th>Date</th><th>SR</th><th>4s</th><th>6s</th></tr>
        <tr><td>20(15)</td><td>IND</td><td>T20I</td><td>Potchefstroom</td><td>10 Dec 26</td><td>133.3</td><td>2</td><td>1</td></tr></table>
        """
        original = cricbuzz.fetch
        try:
            cricbuzz.fetch = lambda _url: html
            records = cricbuzz.make_profile_records("123", "sample-player", "Sample Player",
                "2026-12-28", [], "female")
        finally:
            cricbuzz.fetch = original
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["gender"], "female")
        self.assertEqual(records[0]["format"], "T20I")

    def test_cross_format_history_merger_counts_latest_ten_actual_matches(self):
        rows = []
        for i, fmt in enumerate(["TEST", "ODI", "T20", "T20I", "IT20"] * 2):
            day = f"2026-12-{20-i:02d}"
            url = "https://www.cricbuzz.com/profiles/1431003/riley-kingsell/all-matches/batting"
            rows.append({
                "date": day, "opponent": f"Opponent {i}", "format": fmt, "gender": "male",
                "source": url, "source_url": url,
                "source_name": "Cricbuzz player profile match-history",
                "match_date": day, "fetched_at": "2027-01-02T10:00:00Z",
                "match_id": f"profile-match-{i}",
                "batting": {"runs": i}, "bowling": {"status": "did_not_bowl"},
            })
        self.assertEqual(cricbuzz.verified_history_count(rows, "2027-01-03", "male"), 0)
        merged = cricbuzz.merge_history_records(rows, [], "male", "2027-01-03")
        self.assertEqual(merged, [])
        self.assertTrue(all(not cricbuzz._verified_history_record(row, "male", "2027-01-03") for row in rows))

    def test_riley_kingsell_verified_u19_scorecards_complete_latest_ten_history(self):
        youth = cricbuzz.KNOWN_VERIFIED_CAREER_SCORECARD_RECORDS["rileykingsell"]
        self.assertEqual(
            [(row["date"], row["format"], row["age_group"]) for row in youth],
            [
                ("2024-10-07", "TEST", "U19"),
                ("2024-09-30", "TEST", "U19"),
                ("2024-09-23", "ODI", "U19"),
            ],
        )
        self.assertEqual(cricbuzz.KNOWN_PROFILE_LINKS["rileykingsell"], ("1431003", "riley-kingsell"))
        self.assertTrue(all(cricbuzz._verified_history_record(row, "male", "2027-01-03") for row in youth))
        from history_provenance import canonicalize_history_record, is_complete_history_provenance
        self.assertTrue(all(
            is_complete_history_provenance(canonicalize_history_record(row))
            for row in youth
        ))
        existing = []
        for index, day in enumerate([
            "2026-12-02", "2026-11-15", "2026-10-24", "2026-10-12",
            "2026-10-07", "2026-09-25", "2026-09-22",
        ]):
            url = f"https://apiv2.cricket.com.au/web/views/scorecard?fixtureId={9000 + index}"
            existing.append({
                "date": day, "opponent": f"Opponent {index}", "format": "FC" if index in {0, 4} else "LIST A",
                "gender": "male", "source": url, "source_url": url,
                "source_name": "Cricket Australia official scorecard",
                "match_date": day, "fetched_at": "2027-01-02T17:05:00+05:30",
                "match_id": f"ca_fixture_{9000 + index}",
                "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"},
            })
        merged = cricbuzz.merge_history_records(youth, existing, "male", "2027-01-03")
        self.assertEqual(len(merged), 10)
        self.assertEqual(
            [(row["date"], row["format"], row.get("age_group", "")) for row in merged[-3:]],
            [
                ("2024-10-07", "TEST", "U19"),
                ("2024-09-30", "TEST", "U19"),
                ("2024-09-23", "ODI", "U19"),
            ],
        )
        self.assertEqual(cricbuzz.verified_history_count(merged, "2027-01-03", "male"), 10)

    def test_cross_format_history_rejects_future_wrong_gender_and_unknown_format(self):
        url = "https://www.cricbuzz.com/profiles/1431003/riley-kingsell/all-matches/batting"
        base = {
            "date": "2026-12-20", "opponent": "Opponent", "format": "ODI",
            "gender": "male", "source": url, "match_id": "profile-match",
            "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"},
        }
        rows = [base, dict(base, match_id="future", date="2027-01-03"),
                dict(base, match_id="women", gender="female"),
                dict(base, match_id="unknown", format="UNKNOWN")]
        self.assertEqual(cricbuzz.verified_history_count(rows, "2027-01-03", "male"), 1)



    def test_male_cross_format_history_rejects_womens_format_labels(self):
        url = "https://www.cricbuzz.com/profiles/1431003/riley-kingsell/all-matches/batting"
        row = {
            "date": "2026-12-20", "opponent": "Opponent", "format": "WT20I",
            "gender": "male", "source": url, "match_id": "profile-match",
            "batting": {"runs": 1}, "bowling": {"status": "did_not_bowl"},
        }
        self.assertEqual(cricbuzz.verified_history_count([row], "2027-01-03", "male"), 0)


if __name__ == "__main__":
    unittest.main()
