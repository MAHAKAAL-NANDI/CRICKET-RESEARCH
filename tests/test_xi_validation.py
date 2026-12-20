import unittest
from datetime import datetime, timezone
from scripts.xi_validation import valid_source_url, valid_announcement_timestamp, validate_official_xi

class OfficialXIValidationTests(unittest.TestCase):
    def valid_data(self):
        return {
            "target_match": {"team_1":"Team A","team_2":"Team B","date":"2026-12-19"},
            "official_playing_xi": {
                "status":"confirmed",
                "target_match_key":"Team A|Team B|2026-12-19",
                "source":"https://www.cricket.com.au/matches/example",
                "announced_at":"2026-12-19T10:00:00+00:00",
                "teams":{"Team A":[f"A{i}" for i in range(11)],"Team B":[f"B{i}" for i in range(11)]},
            },
        }

    def test_rejects_host_spoof(self):
        self.assertFalse(valid_source_url("https://evil.com/?next=cricbuzz.com"))
        self.assertFalse(valid_source_url("http://cricbuzz.com/match"))

    def test_accepts_first_party_host_and_rejects_secondary_score_sites(self):
        self.assertTrue(valid_source_url("https://www.cricket.com.au/matches/example"))
        self.assertTrue(valid_source_url("https://www.icc-cricket.com/news/example"))
        self.assertTrue(valid_source_url("https://www.ilt20.ae/match-center/season5/55507/example"))
        self.assertFalse(valid_source_url("https://www.cricbuzz.com/match"))
        self.assertFalse(valid_source_url("https://www.espncricinfo.com/series"))

    def test_requires_timezone_aware_non_future_timestamp(self):
        self.assertFalse(valid_announcement_timestamp("2026-12-19T10:00:00"))
        self.assertFalse(valid_announcement_timestamp("not-a-date"))
        self.assertFalse(valid_announcement_timestamp("2027-01-01T00:00:00+00:00", now=datetime(2026,12,19,tzinfo=timezone.utc)))
        self.assertTrue(valid_announcement_timestamp("2026-12-19T10:00:00Z", now=datetime(2026,12,19,12,tzinfo=timezone.utc)))


    def test_confirmed_xi_replaces_active_squad_but_preserves_history_and_snapshot(self):
        from scripts.poll_cricbuzz_playing_xi import apply_confirmed_xi
        data={
            "target_match":{"team_1":"Team A","team_2":"Team B","date":"2026-12-19"},
            "squad_source":{"fixture_key":"Team A|Team B|2026-12-19","status":"published_match_squads","source":"https://www.cricbuzz.com/squads/123","checked_at":"2026-12-19T08:00:00+00:00"},
            "teams":[
                {"name":"Team A","players":[{"name":f"A{i}","recent_matches":[{"match_id":str(i)}],"history_required_records":10} for i in range(1,13)]},
                {"name":"Team B","players":[{"name":f"B{i}","recent_matches":[],"history_required_records":10} for i in range(1,13)]},
            ],
        }
        selected={"Team A":[f"A{i}" for i in range(1,12)],"Team B":[f"B{i}" for i in range(1,12)]}
        apply_confirmed_xi(data,["Team A","Team B"],selected,"https://www.cricket.com.au/matches/example","2026-12-19T10:00:00+00:00")
        self.assertEqual([len(t["players"]) for t in data["teams"]],[11,11])
        self.assertEqual([p["name"] for p in data["teams"][0]["players"]],selected["Team A"])
        self.assertEqual(data["teams"][0]["players"][0]["recent_matches"],[{"match_id":"1"}])
        self.assertEqual(len(data["published_squad_snapshot"]["teams"][0]["players"]),12)
        self.assertNotIn("A12",[p["name"] for p in data["teams"][0]["players"]])

    def test_requires_exactly_eleven_unique_players_and_exact_fixture(self):
        data=self.valid_data()
        self.assertTrue(validate_official_xi(data)[0])
        data["official_playing_xi"]["teams"]["Team A"][0]="A1"
        self.assertFalse(validate_official_xi(data)[0])
        data=self.valid_data()
        data["official_playing_xi"]["target_match_key"]="other"
        self.assertFalse(validate_official_xi(data)[0])

if __name__ == "__main__":
    unittest.main()


class TestSquareReportSpecification(unittest.TestCase):
    def test_report_canvas_is_square(self):
        from scripts.report_spec import REPORT_WIDTH, REPORT_HEIGHT, REPORT_ASPECT
        self.assertEqual(REPORT_WIDTH, REPORT_HEIGHT)
        self.assertEqual(REPORT_ASPECT, "1:1 square")
