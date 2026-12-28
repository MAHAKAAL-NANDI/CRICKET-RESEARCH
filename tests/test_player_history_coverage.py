import subprocess
import sys
import unittest
from pathlib import Path

from scripts.enforce_t20_histories import normalize_histories
from scripts.validate_research_ready import validate_player_history_coverage

ROOT=Path(__file__).resolve().parents[1]

class PlayerHistoryCoverageTests(unittest.TestCase):
    def player(self,count,status="partial_verified_history"):
        return {
            "name":"Example Player",
            "history_required_records":10,
            "history_status":status,
            "history_checked_at":"2026-12-22T09:00:00+00:00",
            "history_sources_checked":["Google Search"],
            "recent_matches":[
                {"date":f"2026-12-{n:02d}","opponent":f"Opponent {n}","format":"T20",
                 "match_id":f"m{n}","source":f"https://www.google.com/search?q=player+match+{n}",
                 "batting":{"runs":n},"bowling":{"status":"did_not_bowl"}}
                for n in range(1,count+1)
            ],
        }

    def short_audit(self,count):
        player=self.player(count,"complete_career_under_10")
        player["history_career_coverage"]={
            "career_t20_appearances":count,
            "verified_match_records":count,
            "coverage_complete":True,
            "evidence":[
                {"source_url":"https://www.google.com/search?q=player+career+summary",
                 "source_name":"Google Search","finding":f"Google result evidence identifies {count} T20 appearances."},
                {"source_url":"https://www.google.com/search?q=player+all+T20+scorecards",
                 "source_name":"Google Search","finding":f"Independent Google query evidence reconciles {count} T20 records."},
            ],
        }
        return player

    def test_rejects_partial_history_even_when_google_was_checked(self):
        ok,reason=validate_player_history_coverage(self.player(5))
        self.assertFalse(ok)
        self.assertIn("partial histories block report readiness",reason)

    def test_rejects_zero_records_even_after_google_search(self):
        ok,reason=validate_player_history_coverage(self.player(0,"no_verified_records_in_checked_sources"))
        self.assertFalse(ok)
        self.assertIn("no verified player-history records",reason)

    def test_rejects_ten_records_with_non_google_provenance(self):
        player=self.player(10,"complete_last_10")
        player["recent_matches"][0]["source"]="https://www.espncricinfo.com/series/example"
        ok,reason=validate_player_history_coverage(player)
        self.assertFalse(ok)
        self.assertIn("Google Search-only provenance",reason)

    def test_accepts_ten_complete_records_only_with_google_provenance(self):
        ok,reason=validate_player_history_coverage(self.player(10,"complete_last_10"))
        self.assertTrue(ok,reason)

    def test_accepts_complete_short_career_with_two_google_search_audits(self):
        ok,reason=validate_player_history_coverage(self.short_audit(5))
        self.assertTrue(ok,reason)

    def test_rejects_short_career_when_record_count_does_not_equal_career_total(self):
        player=self.short_audit(5)
        player["history_career_coverage"]["career_t20_appearances"]=7
        self.assertFalse(validate_player_history_coverage(player)[0])

    def test_rejects_short_career_with_only_one_google_search_audit(self):
        player=self.short_audit(5)
        player["history_career_coverage"]["evidence"]=player["history_career_coverage"]["evidence"][:1]
        self.assertFalse(validate_player_history_coverage(player)[0])

    def test_rejects_short_career_audit_from_external_sources(self):
        player=self.short_audit(3)
        player["history_career_coverage"]["evidence"][0]["source_url"]="https://www.cricket.com.au/players/example"
        player["history_career_coverage"]["evidence"][1]["source_url"]="https://www.espncricinfo.com/cricketers/example"
        self.assertFalse(validate_player_history_coverage(player)[0])

    def test_history_normalizer_preserves_valid_google_audited_short_career(self):
        key="Team A|Team B|2026-12-26"
        player=self.short_audit(3)
        data={"target_match":{"team_1":"Team A","team_2":"Team B","date":"2026-12-26","format":"T20"},
              "google_search_only":{"target_match_key":key,"checked_at":"2026-12-25T12:00:00+00:00"},
              "teams":[{"name":"Team A","players":[player]}]}
        normalize_histories(data,mark=True,checked="2026-12-25T12:00:00+00:00")
        self.assertEqual(player["history_status"],"complete_career_under_10")
        self.assertEqual(player["history_sources_checked"],["Google Search"])
        self.assertTrue(validate_player_history_coverage(player)[0])

    def test_history_normalizer_downgrades_unsubstantiated_short_career(self):
        key="Team A|Team B|2026-12-26"
        player=self.short_audit(3)
        player["history_career_coverage"]["career_t20_appearances"]=5
        data={"target_match":{"team_1":"Team A","team_2":"Team B","date":"2026-12-26","format":"T20"},
              "google_search_only":{"target_match_key":key,"checked_at":"2026-12-25T12:00:00+00:00"},
              "teams":[{"name":"Team A","players":[player]}]}
        normalize_histories(data,mark=True,checked="2026-12-25T12:00:00+00:00")
        self.assertEqual(player["history_status"],"partial_verified_history")
        self.assertFalse(validate_player_history_coverage(player)[0])

    def test_history_normalizer_never_readds_legacy_provider_sources(self):
        key="Team A|Team B|2026-12-26"
        player=self.player(10,"complete_last_10")
        player["history_sources_checked"]=["Cricsheet match archives","Cricket Australia official scorecards","Google Search"]
        data={"target_match":{"team_1":"Team A","team_2":"Team B","date":"2026-12-26","format":"T20"},
              "google_search_only":{"target_match_key":key,"checked_at":"2026-12-25T12:00:00+00:00"},
              "cricsheet_history_target_key":key,
              "cricket_australia_player_history_target_key":key,
              "teams":[{"name":"Team A","players":[player]}]}
        normalize_histories(data,mark=True,checked="2026-12-25T12:00:00+00:00")
        self.assertEqual(player["history_sources_checked"],["Google Search"])
        self.assertTrue(validate_player_history_coverage(player)[0])

    def test_validator_imports_as_package_from_repository_root(self):
        result=subprocess.run([sys.executable,"-c","import scripts.validate_research_ready"],
            cwd=ROOT,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

if __name__=="__main__":
    unittest.main()
