"""ENGIE Stadium is the sponsor name of Sydney Showground Stadium."""
import unittest

from scripts.fetch_cricsheet_histories import ground_norm
from scripts.fetch_fenstats_venue import apply_filtered_rows
from scripts.fetch_google_discovered_venue import is_eligible_mens_t20_venue_row
from tests.test_renderer_paths import GOOD, RendererPathTests
from tests import test_squad_preview_validation as preview

TARGET = "ENGIE Stadium, Sydney, Australia"
ARCHIVE = "Sydney Showground Stadium"
ROW = {
    "date": "2026-01-12", "teams": "Sydney Thunder vs Melbourne Renegades",
    "score": "150/5 (20.0) vs 151/4 (19.0)", "result": "Melbourne Renegades won by 6 wickets",
    "venue": ARCHIVE, "format": "T20", "gender": "male",
    "source": "https://cricsheet.org/downloads/all_json.zip",
    "validation_status": "verified",
}


class CollectorTests(unittest.TestCase):
    def test_cricsheet_names_match(self):
        self.assertEqual(ground_norm("ENGIE Stadium"), ground_norm(ARCHIVE))

    def test_fenstats_filter_keeps_archive_rows(self):
        data = {"venue_last_10_matches": [ROW], "target_match": {
            "team_1": "Sydney Thunder", "team_2": "Melbourne Renegades", "venue": TARGET}}
        self.assertEqual(len(apply_filtered_rows(data, TARGET, [])), 1)

    def test_google_filter_accepts_archive_name(self):
        self.assertTrue(is_eligible_mens_t20_venue_row(ROW, TARGET, "2026-12-27"))

    def test_other_sydney_ground_still_rejected(self):
        row = dict(ROW, venue="Sydney Cricket Ground")
        self.assertFalse(is_eligible_mens_t20_venue_row(row, TARGET, "2026-12-27"))


class PreviewGateTests(preview.SquadPreviewValidationTests):
    def test_preview_gate_accepts_archive_name_for_sponsor_name(self):
        data = self.sample()
        data["target_match"]["venue"] = TARGET
        for row in data["venue_last_10_matches"]:
            row["venue"] = ARCHIVE
        for rows in data["same_ground_last_5"]["by_team"].values():
            for row in rows:
                row["venue"] = ARCHIVE
        self.validate(data)


class ImageTests(RendererPathTests):
    def test_image_venue_panel_shows_archive_rows(self):
        namespace = self.render()
        data = namespace["DATA"]
        data["target_match"]["venue"] = TARGET
        data["venue_last_10_matches"] = [dict(r, venue=ARCHIVE) for r in GOOD]
        output = self.drawn(namespace, "venue")
        self.assertIn(GOOD[0]["score"].split(" vs ")[0], output)


for cls, keep in ((PreviewGateTests, "test_preview_gate_accepts_archive_name_for_sponsor_name"),
                  (ImageTests, "test_image_venue_panel_shows_archive_rows")):
    for name in dir(cls):
        if name.startswith("test_") and name != keep:
            setattr(cls, name, None)
del RendererPathTests, cls

if __name__ == "__main__":
    unittest.main()
