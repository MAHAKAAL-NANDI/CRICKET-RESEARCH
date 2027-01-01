import json
import unittest
from pathlib import Path

from scripts.history_provenance import is_complete_history_provenance

ROOT = Path(__file__).resolve().parents[1]


class CurrentResearchProvenanceTests(unittest.TestCase):
    def test_every_retained_player_history_row_has_complete_canonical_provenance(self):
        data = json.loads((ROOT / "data" / "research.json").read_text(encoding="utf-8"))
        rows = [
            (player.get("name"), record)
            for team in data.get("teams") or []
            for player in team.get("players") or []
            for record in player.get("recent_matches") or []
        ]
        if not rows:
            self.skipTest(
                "The checked-in research snapshot has no retained player-history rows; "
                "the report-readiness gate must keep this report blocked until histories are populated."
            )
        incomplete = [
            (name, record.get("match_id"), record.get("source_name"), record.get("match_date"), record.get("fetched_at"))
            for name, record in rows
            if (not is_complete_history_provenance(record)
                or not str(record.get("opponent") or "").strip()
                or not isinstance(record.get("batting"), dict) or not record.get("batting")
                or not isinstance(record.get("bowling"), dict) or not record.get("bowling"))
        ]
        self.assertEqual(incomplete, [])


if __name__ == "__main__":
    unittest.main()
