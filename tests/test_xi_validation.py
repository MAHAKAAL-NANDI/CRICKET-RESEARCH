import unittest
from datetime import datetime, timezone
from scripts.xi_validation import valid_source_url, valid_announcement_timestamp, validate_official_xi

class GoogleOnlyXIValidationTests(unittest.TestCase):
    def valid_data(self):
        return {
            "target_match":{"team_1":"Team A","team_2":"Team B","date":"2026-12-19"},
            "official_playing_xi":{
                "status":"confirmed",
                "target_match_key":"Team A|Team B|2026-12-19",
                "source":"https://www.google.com/search?q=Team+A+Team+B+official+playing+XI",
                "verification_method":"Google Search evidence matched exact fixture and explicit playing XI announcement",
                "announced_at":"2026-12-19T10:00:00+00:00",
                "teams":{"Team A":[f"A{i}" for i in range(11)],"Team B":[f"B{i}" for i in range(11)]},
            },
        }

    def test_accepts_only_google_search_result_urls(self):
        self.assertTrue(valid_source_url("https://www.google.com/search?q=playing+XI"))
        self.assertTrue(valid_source_url("https://google.com/search?q=playing+XI"))
        self.assertFalse(valid_source_url("https://www.windiescricket.com/match/1234"))
        self.assertFalse(valid_source_url("https://www.cricbuzz.com/match/1234"))
        self.assertFalse(valid_source_url("https://evil.com/?next=google.com"))
        self.assertFalse(valid_source_url("http://www.google.com/search?q=XI"))
        self.assertFalse(valid_source_url("https://www.google.com/"))

    def test_requires_timezone_aware_non_future_timestamp(self):
        self.assertFalse(valid_announcement_timestamp("2026-12-19T10:00:00"))
        self.assertFalse(valid_announcement_timestamp("not-a-date"))
        self.assertFalse(valid_announcement_timestamp("2027-01-01T00:00:00+00:00",now=datetime(2026,12,19,tzinfo=timezone.utc)))
        self.assertTrue(valid_announcement_timestamp("2026-12-19T10:00:00Z",now=datetime(2026,12,19,12,tzinfo=timezone.utc)))

    def test_accepts_exact_fixture_google_search_xi_with_eleven_per_team(self):
        self.assertTrue(validate_official_xi(self.valid_data())[0])

    def test_rejects_non_google_source_even_when_other_fields_are_complete(self):
        data=self.valid_data()
        data["official_playing_xi"]["source"]="https://www.icc-cricket.com/match/123"
        self.assertFalse(validate_official_xi(data)[0])

    def test_rejects_google_url_without_google_search_verification_method(self):
        data=self.valid_data()
        data["official_playing_xi"]["verification_method"]="Official board scorecard"
        self.assertFalse(validate_official_xi(data)[0])

    def test_rejects_future_observation_time(self):
        data=self.valid_data()
        xi=data["official_playing_xi"]
        xi["announced_at"]="2027-01-01T00:00:00+00:00"
        self.assertFalse(validate_official_xi(data,now=datetime(2026,12,19,tzinfo=timezone.utc))[0])

    def test_rejects_wrong_fixture_and_non_eleven_xi(self):
        data=self.valid_data()
        data["official_playing_xi"]["target_match_key"]="other"
        self.assertFalse(validate_official_xi(data)[0])
        data=self.valid_data()
        data["official_playing_xi"]["teams"]["Team A"].pop()
        self.assertFalse(validate_official_xi(data)[0])

if __name__=="__main__":
    unittest.main()
