import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.select_research_slots import select_research_slots


class SelectResearchSlotsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.paths = {"1": self.root / "slot1.json", "2": self.root / "slot2.json"}

    def write_fixture(self, slot, date, time):
        self.paths[slot].write_text(json.dumps({
            "target_match": {"date": date, "time": time}
        }), encoding="utf-8")

    def test_push_selects_only_future_slot_when_slot_one_has_started(self):
        self.write_fixture("1", "2026-12-30", "1:45 PM IST")
        self.write_fixture("2", "2026-12-30", "9:30 PM IST")
        now = datetime(2026, 12, 30, 9, 40, tzinfo=timezone.utc)
        self.assertEqual(select_research_slots(now=now, fixture_paths=self.paths), ["2"])

    def test_push_selects_both_slots_when_both_kickoffs_are_future(self):
        self.write_fixture("1", "2026-12-31", "1:45 PM IST")
        self.write_fixture("2", "2026-12-31", "9:30 PM IST")
        now = datetime(2026, 12, 30, 9, 40, tzinfo=timezone.utc)
        self.assertEqual(select_research_slots(now=now, fixture_paths=self.paths), ["1", "2"])

    def test_manual_dispatch_honours_requested_slot_even_if_started(self):
        self.write_fixture("1", "2026-12-30", "1:45 PM IST")
        now = datetime(2026, 12, 30, 9, 40, tzinfo=timezone.utc)
        self.assertEqual(select_research_slots(now=now, requested_slot="1", fixture_paths=self.paths), ["1"])

    def test_manual_dispatch_skips_requested_slot_when_fixture_is_missing(self):
        self.assertEqual(select_research_slots(requested_slot="2", fixture_paths=self.paths), [])

    def test_malformed_fixture_is_not_auto_selected(self):
        self.paths["1"].write_text("{bad json", encoding="utf-8")
        self.write_fixture("2", "2026-12-30", "9:30 PM IST")
        now = datetime(2026, 12, 30, 9, 40, tzinfo=timezone.utc)
        self.assertEqual(select_research_slots(now=now, fixture_paths=self.paths), ["2"])

    def test_rejects_naive_current_time(self):
        with self.assertRaises(ValueError):
            select_research_slots(now=datetime(2026, 12, 30, 9, 40), fixture_paths=self.paths)


if __name__ == "__main__":
    unittest.main()
