import json
import tempfile
import unittest
from pathlib import Path

from scripts.fetch_match_squads import (
    BoardOrLeagueFallbackAdapter,
    CricbuzzSquadAdapter,
    FixtureSpec,
    collect_fixture_squads,
)


class UniversalSquadCollectorTests(unittest.TestCase):
    def test_fixture_isolation_no_stale_leakage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = FixtureSpec("ODI", "SA-W", "IND-W", "2026-12-19")
            second = FixtureSpec("BBL", "Sydney Sixers", "Melbourne Stars", "2026-12-21")
            adapter = BoardOrLeagueFallbackAdapter(fetcher=lambda f: {
                "team_a_players": [f"SA_{i}" for i in range(15)],
                "team_b_players": [f"IND_{i}" for i in range(15)],
                "source_url": "https://www.bcci.tv/fixtures/f1",
            })
            collect_fixture_squads(first, [adapter], root)
            unavailable = collect_fixture_squads(
                second, [CricbuzzSquadAdapter(fetcher=None)], root
            )
            self.assertEqual(unavailable.status, "UNAVAILABLE")
            self.assertEqual(unavailable.teams["Melbourne Stars"], [])
            self.assertNotEqual(first.normalized_id(), second.normalized_id())

    def test_squad_and_toss_do_not_promote_to_xi(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = FixtureSpec("IPL", "MI", "CSK", "2027-04-05")
            raw = {
                "team_a_players": [f"MI_{i}" for i in range(18)],
                "team_b_players": [f"CSK_{i}" for i in range(18)],
                "is_official_xi": True,
                "toss_time_utc": "2027-04-05T13:30:00Z",
                "source_url": "https://www.bcci.tv/fixtures/mi-csk",
            }
            result = collect_fixture_squads(
                fixture, [BoardOrLeagueFallbackAdapter(fetcher=lambda f: raw)], Path(tmp)
            )
            self.assertEqual(result.status, "FULL_SQUAD")
            self.assertEqual(len(result.teams["MI"]), 18)
            self.assertIsNone(result.xi_announced_at_utc)

    def test_confirmed_xi_requires_separate_exact_eleven_and_announcement_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = FixtureSpec("IPL", "MI", "CSK", "2027-04-05")
            raw = {
                "team_a_players": [f"MI_squad_{i}" for i in range(15)],
                "team_b_players": [f"CSK_squad_{i}" for i in range(15)],
                "official_xi_team_a_players": [f"MI_XI_{i}" for i in range(11)],
                "official_xi_team_b_players": [f"CSK_XI_{i}" for i in range(11)],
                "is_official_xi": True,
                "toss_time_utc": "2027-04-05T13:30:00Z",
                "xi_announced_at_utc": "2027-04-05T13:32:10Z",
                "source_url": "https://www.bcci.tv/fixtures/mi-csk",
            }
            result = collect_fixture_squads(
                fixture, [BoardOrLeagueFallbackAdapter(fetcher=lambda f: raw)], Path(tmp)
            )
            self.assertEqual(result.status, "CONFIRMED_XI")
            self.assertEqual(len(result.teams["MI"]), 11)
            self.assertEqual(len(result.teams["CSK"]), 11)
            self.assertEqual(result.teams["MI"][0], "MI_XI_0")
            saved = json.loads(
                (Path(tmp) / "fixtures" / fixture.normalized_id() / "squads.json").read_text()
            )
            self.assertEqual(saved["payload_sha256"], result.payload_sha256)

    def test_no_truncation_and_untrusted_source_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = FixtureSpec("T20", "AUS", "ENG", "2027-01-10")
            raw = {
                "team_a_players": [f"AUS_{i}" for i in range(15)],
                "team_b_players": [f"ENG_{i}" for i in range(15)],
                "is_official_xi": True,
                "official_xi_team_a_players": [f"AUS_XI_{i}" for i in range(11)],
                "official_xi_team_b_players": [f"ENG_XI_{i}" for i in range(11)],
                "xi_announced_at_utc": "2027-01-10T10:00:00Z",
                "source_url": "https://example.invalid/fake",
            }
            result = collect_fixture_squads(
                fixture, [BoardOrLeagueFallbackAdapter(fetcher=lambda f: raw)], Path(tmp)
            )
            self.assertEqual(result.status, "UNAVAILABLE")
            self.assertEqual(result.teams["AUS"], [])

    def test_cricbuzz_is_preview_only_not_official_xi_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = FixtureSpec("ODI", "A", "B", "2027-01-10")
            raw = {
                "team_a_players": [f"A_{i}" for i in range(11)],
                "team_b_players": [f"B_{i}" for i in range(11)],
                "is_official_xi": True,
                "official_xi_team_a_players": [f"A_XI_{i}" for i in range(11)],
                "official_xi_team_b_players": [f"B_XI_{i}" for i in range(11)],
                "xi_announced_at_utc": "2027-01-10T10:00:00Z",
                "source_url": "https://www.cricbuzz.com/cricket-match-facts/12345/",
            }
            result = collect_fixture_squads(
                fixture, [CricbuzzSquadAdapter(fetcher=lambda f: raw)], Path(tmp)
            )
            self.assertEqual(result.status, "FULL_SQUAD")


if __name__ == "__main__":
    unittest.main()
