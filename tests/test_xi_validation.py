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
                "source":"https://www.windiescricket.com/match/1234",
                "announced_at":"2026-12-19T10:00:00+00:00",
                "teams":{"Team A":[f"A{i}" for i in range(11)],"Team B":[f"B{i}" for i in range(11)]},
                "player_roles":{"Team A":{f"A{i}":"Unverified" for i in range(11)},"Team B":{f"B{i}":"Unverified" for i in range(11)}},
            },
        }

    def test_rejects_host_spoof(self):
        self.assertFalse(valid_source_url("https://evil.com/?next=cricbuzz.com"))
        self.assertFalse(valid_source_url("http://cricbuzz.com/match"))

    def test_accepts_approved_host_and_subdomain(self):
        self.assertTrue(valid_source_url("https://www.windiescricket.com/match"))
        self.assertTrue(valid_source_url("https://www.pcb.com.pk/series"))
        self.assertTrue(valid_source_url("https://www.cricket.com.au/match"))
        self.assertTrue(valid_source_url("https://www.hobarthurricanes.com.au/team"))
        self.assertFalse(valid_source_url("https://www.cricbuzz.com/match"))
        self.assertFalse(valid_source_url("https://www.espncricinfo.com/series"))

    def test_requires_timezone_aware_non_future_timestamp(self):
        self.assertFalse(valid_announcement_timestamp("2026-12-19T10:00:00"))
        self.assertFalse(valid_announcement_timestamp("not-a-date"))
        self.assertFalse(valid_announcement_timestamp("2027-01-01T00:00:00+00:00", now=datetime(2026,12,19,tzinfo=timezone.utc)))
        self.assertTrue(valid_announcement_timestamp("2026-12-19T10:00:00Z", now=datetime(2026,12,19,12,tzinfo=timezone.utc)))

    def test_verifier_never_promotes_scorecard_without_announced_at(self):
        from pathlib import Path
        verifier = Path("scripts/verify_official_board_xi.py").read_text(encoding="utf-8")
        self.assertIn('if not announced_at and source_type != "official_live_scorecard":', verifier)
        self.assertIn("official live scorecard", verifier)
        self.assertIn("observed_at", verifier)
        self.assertIn("def store_if_valid_official_xi(data, xi):", verifier)
        for source in ("bcci_xi", "ca_xi", "icc_xi"):
            self.assertIn(f"store_if_valid_official_xi(data, {source})", verifier)
        self.assertIn("final_xi = {", verifier)
        self.assertIn("store_if_valid_official_xi(data, final_xi)", verifier)
        self.assertIn("Rendered official-board XI rejected by shared readiness validator", verifier)

    def test_accepts_observed_time_for_exact_official_scorecard_xi(self):
        data=self.valid_data()
        xi=data["official_playing_xi"]
        xi["source"]="https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40727"
        xi["source_type"]="official_live_scorecard"
        xi["announced_at"]=None
        xi["observed_at"]="2026-12-19T10:05:00+00:00"
        xi["verification_method"]="Exact fixture verified on an official live scorecard; explicit Playing XI section, exactly 11 names per side."
        self.assertTrue(validate_official_xi(data)[0])

    def test_rejects_observed_time_without_explicit_xi_evidence(self):
        data=self.valid_data()
        xi=data["official_playing_xi"]
        xi["source"]="https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40727"
        xi["source_type"]="official_live_scorecard"
        xi["announced_at"]=None
        xi["observed_at"]="2026-12-19T10:05:00+00:00"
        xi["verification_method"]="Official match scorecard."
        self.assertFalse(validate_official_xi(data)[0])

    def test_rejects_future_observation_time(self):
        data=self.valid_data()
        xi=data["official_playing_xi"]
        xi["source_type"]="official_live_scorecard"
        xi["announced_at"]=None
        xi["observed_at"]="2027-01-01T00:00:00+00:00"
        xi["verification_method"]="Exact fixture verified on an official live scorecard; explicit Playing XI section, exactly 11 names per side."
        self.assertFalse(validate_official_xi(data)[0])

    def test_accepts_fixture_bound_bcci_scorecard_observation(self):
        data=self.valid_data()
        xi=data["official_playing_xi"]
        xi["source"]="https://www.bcci.tv/api/bff/feed/v1/matches/123/scorecard"
        xi["source_type"]="official_live_scorecard"
        xi["announced_at"]=None
        xi["observed_at"]="2026-12-19T10:05:00+00:00"
        xi["verification_method"]="Fixture-bound official BCCI scorecard JSON API: fixture date and team labels matched; exactly 11 unique player IDs/names per side."
        self.assertTrue(validate_official_xi(data)[0])

    def test_accepts_cricket_australia_scorecard_observation(self):
        data=self.valid_data()
        xi=data["official_playing_xi"]
        xi["source"]="https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=40727"
        xi["source_type"]="official_live_scorecard"
        xi["announced_at"]=None
        xi["observed_at"]="2026-12-19T10:05:00+00:00"
        xi["verification_method"]="Cricket Australia official scorecard API; exact fixture date and both team identities matched; exactly 11 non-twelfth players verified per team."
        self.assertTrue(validate_official_xi(data)[0])

    def test_rejects_third_party_cricbuzz_as_official_xi_source(self):
        data=self.valid_data()
        xi=data["official_playing_xi"]
        xi["source"]="https://www.cricbuzz.com/cricket-match-squads/151646/ind-vs-sl"
        xi["source_type"]="live_scorecard"
        xi["announced_at"]="2026-12-19T10:00:00+00:00"
        self.assertFalse(validate_official_xi(data)[0])

    def test_verifier_supported_official_boards_are_allowed_by_shared_validation(self):
        for host in ("tigercricket.com.bd", "cricket.af", "hkcricket.org", "cricketnepal.org.np", "cricketmalaysia.com", "cricketnamibia.com", "cricketscotland.com", "emiratescricket.com", "usacricket.org", "ugandacricket.com", "kncb.nl", "bcb.bd"):
            with self.subTest(host=host):
                self.assertTrue(valid_source_url("https://www." + host + "/fixture"))

    def test_tom_rogers_and_full_cricbuzz_name_normalize_identically(self):
        from scripts.xi_validation import normalized_name
        self.assertEqual(normalized_name("Tom Rogers"), normalized_name("Thomas Stewart Rogers"))

    def test_rejects_confirmed_xi_with_empty_player_roles(self):
        data = self.valid_data()
        data["official_playing_xi"]["player_roles"] = {}
        valid, reason = validate_official_xi(data)
        self.assertFalse(valid)
        self.assertIn("player_roles", reason)

    def test_requires_exactly_eleven_unique_players_and_exact_fixture(self):
        data=self.valid_data()
        self.assertTrue(validate_official_xi(data)[0])
        data["official_playing_xi"]["teams"]["Team A"][0]="A1"
        self.assertFalse(validate_official_xi(data)[0])
        data=self.valid_data()
        data["official_playing_xi"]["target_match_key"]="other"
        self.assertFalse(validate_official_xi(data)[0])

    def test_approved_bcci_scorecard_vendor_hosts_are_allowlisted(self):
        self.assertTrue(valid_source_url("https://scores-bcci.epicon.in/domestic/match/1"))
        self.assertTrue(valid_source_url("https://bccitv-widget.epicon.in/domestic/match/1"))
        self.assertFalse(valid_source_url("https://random.epicon.in/match/1"))

if __name__ == "__main__":
    unittest.main()


class TestSquareReportSpecification(unittest.TestCase):
    def test_report_canvas_is_portrait(self):
        from scripts.report_spec import REPORT_WIDTH, REPORT_HEIGHT, REPORT_ASPECT
        self.assertGreater(REPORT_HEIGHT, REPORT_WIDTH)
        self.assertEqual(REPORT_ASPECT, "portrait, trimmed to content")
