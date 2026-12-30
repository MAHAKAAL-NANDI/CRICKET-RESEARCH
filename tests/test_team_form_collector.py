import unittest
from pathlib import Path
import tempfile

from scripts.scorecard_validation import ScorecardCache
from scripts.team_form_collector import collect_last_five, collect_from_discovered_urls


TEAM_A = {"team_id": "6", "team_slug": "india", "team_name": "India"}
TEAM_B = {"team_id": "7", "team_slug": "pakistan", "team_name": "Pakistan"}


def record(match_id, day, **overrides):
    row = {
        "match_id": str(match_id), "match_date": f"2025-01-{day:02d}",
        "match_format": "T20", "match_gender": "male",
        "match_result": "India won by 5 wickets" if day % 2 else "Pakistan won by 10 runs",
        "dls_applied": False, "validation_status": "verified",
        "teams": [TEAM_A.copy(), TEAM_B.copy()],
        "innings": [
            {"team": "India", "team_id": "6", "team_slug": "india",
             "total_runs": 160 + day, "wickets": 5},
            {"team": "Pakistan", "team_id": "7", "team_slug": "pakistan",
             "total_runs": 150 + day, "wickets": 8},
        ],
        "source": f"https://www.espncricinfo.com/series/x/match/{match_id}/match-{match_id}/full-scorecard",
        "source_url": f"https://www.espncricinfo.com/series/x/match/{match_id}/match-{match_id}/full-scorecard",
    }
    row.update(overrides)
    return row


class TeamFormCollectorTests(unittest.TestCase):
    def rows(self):
        return [record(i, i) for i in range(1, 13)]

    def collect(self, rows, urls=None, target="2025-02-01", teams=None):
        return collect_last_five(
            rows, teams=[TEAM_A, TEAM_B] if teams is None else teams,
            target_date=target,
            google_discovered_source_urls=(
                [row["source_url"] for row in rows] if urls is None else urls
            ),
        )

    def test_latest_five_per_team_sorted_after_qualifying_filters(self):
        rows = self.rows() + [
            record(20, 20, teams=[{"team_id": "60", "team_slug": "india-a", "team_name": "India A"}, TEAM_B]),
            record(21, 21, match_gender="female"),
            record(22, 22, match_format="ODI"),
            record(23, 23, dls_applied=True, validation_status="dls_verified"),
            record(24, 24, match_result="Match abandoned"),
            record(25, 25, match_result="No result"),
        ]
        result = self.collect(rows)
        self.assertEqual(result["status"], "verified", result)
        for team_id in ("6", "7"):
            window = result["by_team"][team_id]["records"]
            self.assertEqual([row["match_id"] for row in window], ["12", "11", "10", "9", "8"])
            self.assertTrue(all(row["source"] == row["source_url"] for row in window))

    def test_incomplete_sample_is_per_team_and_never_backfills_exclusions(self):
        rows = self.rows()[:4] + [
            record(20, 20, match_gender="female"),
            record(21, 21, match_format="ODI"),
            record(22, 22, dls_applied=True, validation_status="dls_verified"),
            record(23, 23, match_result="No result"),
        ]
        result = self.collect(rows)
        self.assertEqual(result["status"], "incomplete_sample")
        self.assertEqual(result["by_team"]["6"]["qualifying_count"], 4)
        self.assertEqual(result["by_team"]["7"]["qualifying_count"], 4)

    def test_exact_team_id_and_slug_prevent_senior_a_team_and_u19_collisions(self):
        rows = self.rows()[:5]
        rows[0]["teams"][0] = {"team_id": "60", "team_slug": "india-a", "team_name": "India A"}
        rows[0]["innings"][0]["team_id"] = "60"
        rows[0]["innings"][0]["team_slug"] = "india-a"
        result = self.collect(rows)
        self.assertEqual(result["status"], "incomplete_sample")

    def test_requires_canonical_google_discovery_provenance(self):
        rows = self.rows()[:5]
        rows[0]["source"] = "https://unrelated.example/scorecard"
        self.assertEqual(self.collect(rows)["status"], "incomplete_sample")
        self.assertEqual(self.collect(self.rows(), urls=[])["status"], "empty_discovery")

    def test_excludes_target_date_unverified_and_wrong_gender(self):
        rows = self.rows()[:7]
        rows[0]["match_date"] = "2025-01-31"
        rows[1]["validation_status"] = "rejected"
        rows[2]["match_gender"] = "female"
        result = self.collect(rows, target="2025-01-31")
        self.assertEqual(result["status"], "incomplete_sample")
        self.assertEqual(result["by_team"]["6"]["qualifying_count"], 4)

    def test_duplicate_team_identity_is_rejected(self):
        result = self.collect(self.rows(), teams=[TEAM_A, TEAM_A])
        self.assertEqual(result["status"], "invalid_team_identity")

    def test_real_espn_fixture_extracts_team_ids_and_parser_cache_path(self):
        fixture = (Path(__file__).parent / "fixtures" / "espncricinfo" /
                   "india-pakistan-asia-cup-2025.html").read_text(encoding="utf-8")
        url = ("https://www.espncricinfo.com/series/men-s-t20-asia-cup-2025-1496919/"
               "india-vs-pakistan-6th-match-group-a-1496925/full-scorecard")
        with tempfile.TemporaryDirectory() as directory:
            cache = ScorecardCache(Path(directory) / "scorecards.sqlite")
            result = collect_from_discovered_urls(
                [url], teams=[TEAM_A, TEAM_B], target_date="2025-09-15",
                cache=cache, fetcher=lambda requested: fixture,
            )
            self.assertEqual(result["status"], "incomplete_sample")
            self.assertEqual(result["retrieved_scorecard_count"], 1)
            self.assertEqual(result["by_team"]["6"]["qualifying_count"], 1)
            row = result["by_team"]["6"]["records"][0]
            self.assertEqual(row["opponent_id"], "7")
            self.assertEqual(row["opponent_slug"], "pakistan")
            self.assertIsNotNone(cache.get(url))


if __name__ == "__main__":
    unittest.main()
