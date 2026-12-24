import unittest
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import verify_official_board_xi as verifier
from xi_validation import validate_official_xi

class OfficialBoardVerifierTests(unittest.TestCase):
    def test_accepts_https_approved_board_host(self):
        self.assertTrue(verifier.valid_official_url("https://www.icc-cricket.com/matches/example"))

    def test_rejects_third_party_and_http(self):
        self.assertFalse(verifier.valid_official_url("https://www.cricbuzz.com/scorecard"))
        self.assertFalse(verifier.valid_official_url("http://www.icc-cricket.com/matches/example"))

    def test_timestamp_requires_timezone_and_not_future(self):
        self.assertTrue(verifier.valid_timestamp("2026-12-20T10:00:00+05:30"))
        self.assertFalse(verifier.valid_timestamp("2026-12-20T10:00:00"))
        self.assertFalse(verifier.valid_timestamp("2999-01-01T00:00:00Z"))

    def test_name_normalization(self):
        self.assertEqual(verifier.norm("A. B-Campbell"), "abcampbell")

    def test_icc_match_centre_confirms_only_explicit_eleven_player_panels(self):
        teams = {
            "India": [f"India Player {i}" for i in range(1, 12)],
            "Sri Lanka": [f"Sri Lanka Player {i}" for i in range(1, 12)],
        }
        def team_panel(team, names, label="Playing XI"):
            links = "".join(
                f'<div><a class="si-player-name-wrap" href="https://www.icc-cricket.com/rankings/{i}/{name.lower().replace(" ", "-")}">{name}</a></div>'
                for i, name in enumerate(names, 1)
            )
            return f'<h3 class="si-team-name"><span>{team}</span></h3><label class="si-title">{label}</label>{links}'
        page = (
            "<html><body><div>Thursday 24th December 2026</div>"
            + team_panel("India", teams["India"])
            + team_panel("Sri Lanka", teams["Sri Lanka"])
            + "</body></html>"
        )
        data = {
            "teams": [{"name": team, "players": [{"name": name} for name in names]} for team, names in teams.items()]
        }
        match = {
            "team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-24",
            "icc_match_url": "https://www.icc-cricket.com/matches/270285/india-vs-sri-lanka",
        }
        result = verifier.discover_icc_official_xi(match, data, fetcher=lambda url: (page, url))
        self.assertIsNotNone(result)
        self.assertEqual([len(result["teams"][team]) for team in teams], [11, 11])
        self.assertEqual(result["source_type"], "official_live_scorecard")
        self.assertTrue(validate_official_xi({"target_match": match, "official_playing_xi": result})[0])

    def test_icc_squad_list_is_not_mistaken_for_playing_xi(self):
        teams = {
            "India": [f"India Player {i}" for i in range(1, 16)],
            "Sri Lanka": [f"Sri Lanka Player {i}" for i in range(1, 16)],
        }
        def panel(team, names):
            links = "".join(
                f'<a class="si-player-name-wrap" href="https://www.icc-cricket.com/rankings/{i}/player">{name}</a>'
                for i, name in enumerate(names, 1)
            )
            return f'<h3 class="si-team-name">{team}</h3><label class="si-title">Squads</label>{links}'
        page = "<div>24th December 2026</div>" + panel("India", teams["India"]) + panel("Sri Lanka", teams["Sri Lanka"])
        data = {"teams": [{"name": team, "players": [{"name": name} for name in names]} for team, names in teams.items()]}
        match = {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-24",
                 "icc_match_url": "https://www.icc-cricket.com/matches/270285/india-vs-sri-lanka"}
        self.assertIsNone(verifier.discover_icc_official_xi(match, data, fetcher=lambda url: (page, url)))

    def test_rejects_saved_page_for_wrong_fixture_date(self):
        teams = {
            "India": [f"India Player {i}" for i in range(1, 12)],
            "Sri Lanka": [f"Sri Lanka Player {i}" for i in range(1, 12)],
        }
        def panel(team, names):
            links = "".join(
                f'<a class="si-player-name-wrap" href="https://www.icc-cricket.com/rankings/{i}/player">{name}</a>'
                for i, name in enumerate(names, 1)
            )
            return f'<h3 class="si-team-name">{team}</h3><label class="si-title">Playing XI</label>{links}'
        page = "<div>Friday 25th December 2026</div>" + panel("India", teams["India"]) + panel("Sri Lanka", teams["Sri Lanka"])
        data = {"teams": [{"name": team, "players": [{"name": name} for name in names]} for team, names in teams.items()]}
        match = {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-24",
                 "icc_match_url": "https://www.icc-cricket.com/matches/270285/india-vs-sri-lanka"}
        self.assertIsNone(verifier.discover_icc_official_xi(match, data, fetcher=lambda url: (page, url)))

    def test_rejects_saved_page_with_only_ten_players_for_a_team(self):
        teams = {
            "India": [f"India Player {i}" for i in range(1, 12)],
            "Sri Lanka": [f"Sri Lanka Player {i}" for i in range(1, 11)],
        }
        def panel(team, names):
            links = "".join(
                f'<a class="si-player-name-wrap" href="https://www.icc-cricket.com/rankings/{i}/player">{name}</a>'
                for i, name in enumerate(names, 1)
            )
            return f'<h3 class="si-team-name">{team}</h3><label class="si-title">Playing XI</label>{links}'
        page = "<div>Thursday 24th December 2026</div>" + panel("India", teams["India"]) + panel("Sri Lanka", teams["Sri Lanka"])
        data = {"teams": [{"name": team, "players": [{"name": name} for name in names]} for team, names in teams.items()]}
        match = {"team_1": "India", "team_2": "Sri Lanka", "date": "2026-12-24",
                 "icc_match_url": "https://www.icc-cricket.com/matches/270285/india-vs-sri-lanka"}
        self.assertIsNone(verifier.discover_icc_official_xi(match, data, fetcher=lambda url: (page, url)))

if __name__ == "__main__":
    unittest.main()
