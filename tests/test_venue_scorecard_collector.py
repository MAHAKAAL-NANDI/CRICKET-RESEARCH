import unittest
from pathlib import Path
import tempfile

from scripts.scorecard_validation import ScorecardCache
from scripts.venue_scorecard_collector import collect_last_ten, collect_from_discovered_urls


def record(match_id, day, **overrides):
    result = "Team A won by 10 runs" if day % 2 else "Team B won by 2 wickets"
    row = {
        "match_id": str(match_id), "match_date": f"2025-01-{day:02d}",
        "match_format": "T20", "match_gender": "male",
        "match_result": result, "venue_id": "392627",
        "venue_slug": "dubai-international-cricket-stadium",
        "venue_name": "Dubai International Cricket Stadium",
        "dls_applied": False, "validation_status": "verified",
        "source": f"https://www.espncricinfo.com/series/x/match/{match_id}/match-{match_id}/full-scorecard",
        "source_url": f"https://www.espncricinfo.com/series/x/match/{match_id}/match-{match_id}/full-scorecard",
        "innings": (
            [{"team": "Team A", "total_runs": 160 + day, "wickets": 5},
             {"team": "Team B", "total_runs": 150 + day, "wickets": 8}]
            if day % 2 else
            [{"team": "Team A", "total_runs": 150 + day, "wickets": 8},
             {"team": "Team B", "total_runs": 160 + day, "wickets": 5}]
        ),
    }
    row.update(overrides)
    return row


class VenueScorecardCollectorTests(unittest.TestCase):
    def records(self):
        return [record(i, i) for i in range(1, 13)]

    def discovered(self, rows):
        return [row["source_url"] for row in rows]

    def collect(self, rows, urls=None, target="2025-02-01"):
        return collect_last_ten(
            rows, venue_id="392627",
            venue_slug="dubai-international-cricket-stadium",
            target_date=target,
            google_discovered_source_urls=self.discovered(rows) if urls is None else urls,
        )

    def test_selects_latest_ten_after_all_exclusions(self):
        rows = self.records()
        rows += [
            record(20, 20, venue_id="999"),
            record(21, 21, venue_slug="nearby-ground"),
            record(22, 22, match_gender="female"),
            record(23, 23, match_format="ODI"),
            record(24, 24, dls_applied=True, validation_status="dls_verified"),
            record(25, 25, match_result="Match abandoned"),
            record(26, 26, match_result="No result"),
        ]
        result = self.collect(rows)
        self.assertEqual(result["status"], "verified", result)
        self.assertEqual(len(result["records"]), 10)
        self.assertEqual([r["match_id"] for r in result["records"]],
                         [str(i) for i in range(12, 2, -1)])

    def test_exclusions_before_slice_never_backfill(self):
        rows = self.records()[:9] + [
            record(30, 30, match_gender="female"),
            record(31, 31, match_format="ODI"),
            record(32, 32, dls_applied=True, validation_status="dls_verified"),
            record(33, 33, match_result="No result"),
        ]
        result = self.collect(rows)
        self.assertEqual(result["status"], "incomplete_sample")
        self.assertEqual(result["qualifying_count"], 9)
        self.assertEqual(len(result["records"]), 9)

    def test_name_only_fixture_uses_structured_ground_name_without_fake_ids(self):
        rows = [
            record(i, i, venue_id="987654",
                   venue_slug="brisbane-cricket-ground-brisbane",
                   venue_name="Brisbane Cricket Ground")
            for i in range(1, 13)
        ]
        result = collect_last_ten(
            rows, venue_id="", venue_slug="",
            venue_name="The Gabba, Brisbane, Australia",
            target_date="2025-02-01",
            google_discovered_source_urls=self.discovered(rows),
        )
        self.assertEqual(result["status"], "verified", result)
        self.assertEqual(len(result["records"]), 10)

    def test_name_only_matching_still_requires_a_ground_name(self):
        rows = self.records()
        result = collect_last_ten(
            rows, venue_id="", venue_slug="", venue_name="",
            target_date="2025-02-01",
            google_discovered_source_urls=self.discovered(rows),
        )
        self.assertEqual(result["status"], "invalid_venue_identity")

    def test_exact_ground_id_and_slug_reject_similarly_named_grounds(self):
        rows = self.records()[:11]
        rows[0]["venue_id"] = "different-id"
        rows[1]["venue_slug"] = "dubai-international-cricket-stadium-annex"
        result = self.collect(rows)
        self.assertEqual(result["status"], "incomplete_sample")

    def test_requires_google_discovery_and_matching_canonical_provenance(self):
        rows = self.records()[:10]
        rows[0]["source"] = "https://unrelated.example/scorecard"
        self.assertEqual(self.collect(rows)["status"], "incomplete_sample")
        self.assertEqual(self.collect(self.records(), urls=[])["status"], "empty_discovery")

    def test_excludes_target_date_and_unverified_records(self):
        rows = self.records()[:11]
        rows[0]["match_date"] = "2025-01-31"
        rows[1]["validation_status"] = "rejected"
        result = self.collect(rows, target="2025-01-31")
        self.assertEqual(result["status"], "incomplete_sample")
        self.assertEqual(result["qualifying_count"], 9)


    def test_real_espn_fixture_is_fetched_parsed_and_cached(self):
        fixture = (Path(__file__).parent / "fixtures" / "espncricinfo" /
                   "india-pakistan-asia-cup-2025.html").read_text(encoding="utf-8")
        url = ("https://www.espncricinfo.com/series/men-s-t20-asia-cup-2025-1496919/"
               "india-vs-pakistan-6th-match-group-a-1496925/full-scorecard")
        with tempfile.TemporaryDirectory() as directory:
            cache = ScorecardCache(Path(directory) / "scorecards.sqlite")
            result = collect_from_discovered_urls(
                [url], venue_id="392627",
                venue_slug="dubai-international-cricket-stadium",
                target_date="2025-09-15", cache=cache,
                fetcher=lambda requested: fixture,
            )
            self.assertEqual(result["status"], "incomplete_sample")
            self.assertEqual(result["retrieved_scorecard_count"], 1)
            self.assertEqual(result["records"][0]["match_id"], "1496925")
            self.assertEqual(result["records"][0]["venue_id"], "392627")
            self.assertIsNotNone(cache.get(url))


if __name__ == "__main__":
    unittest.main()
