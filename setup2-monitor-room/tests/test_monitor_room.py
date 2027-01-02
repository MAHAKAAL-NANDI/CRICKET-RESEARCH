import importlib.util
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "monitor_room.py"
spec = importlib.util.spec_from_file_location("monitor_room", MODULE)
mr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mr)


def player_record(name):
    recent = [{
        "match_id": f"{name}-{i}", "date": f"2025-12-{i:02d}",
        "format": "T20", "gender": "male", "source_url": "https://www.espncricinfo.com/",
        "batting": {"runs": 10 + i}, "bowling": {"status": "did_not_bowl"}
    } for i in range(1, 11)]
    return {
        "name": name, "history_status": "complete_last_10",
        "history_required_records": 10, "history_verified_records": 10,
        "history_checked_at": "2025-12-29T12:00:00Z",
        "history_sources_checked": ["https://www.icc-cricket.com/", "https://www.espncricinfo.com/"],
        "recent_matches": recent,
    }


def report():
    teams = {"Alpha": [f"A{i}" for i in range(15)], "Beta": [f"B{i}" for i in range(15)]}
    return {
        "schema_version": "1.0", "report_status": "complete", "report_stage": "squad_preview",
        "match": {"team_1": "Alpha", "team_2": "Beta", "date": "2025-12-30",
                  "scheduled_start_utc": "2025-12-30T10:00:00Z", "venue": "Ground"},
        "sections": {
            "head_to_head": {"complete": True, "verified_records": [{"source":"https://example.com"} for _ in range(5)]},
            "team_form": {"complete": True, "verified_records": [{"source":"https://example.com"} for _ in range(10)]},
            "venue_last_10": {"complete": True, "verified_records": [{"source":"https://example.com"} for _ in range(10)]},
            "same_ground_last_5": {"complete": True, "verified_records": [{"source":"https://example.com"} for _ in range(2)]},
            "ground_stats": {"complete": True, "verified_records": [{"average_first_innings":150}]},
            "team_1_players": {"complete": True, "verified_records": [player_record(f"A{i}") for i in range(15)]},
            "team_2_players": {"complete": True, "verified_records": [player_record(f"B{i}") for i in range(15)]},
        },
        "published_squads": teams,
    }


def event(state, teams, source_type="official"):
    return {"match_key": state["match_key"], "source_url": "https://www.icc-cricket.com/matches/123/scorecard",
            "source_type": source_type, "observed_at": "2025-12-30T09:10:00Z",
            "announced_at": "2025-12-30T09:05:00Z", "teams": teams}


class MonitorRoomTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        mr.STATE, mr.EVENTS, mr.CACHE, mr.OUTPUT, mr.INBOX = [root / n for n in ("state", "events", "cache", "output", "inbox")]
        self.data = report()
        self.key = mr.validate_report(self.data)
        self.state = {"match_key": self.key, "match": self.data["match"],
                      "official_xi": {"status": "pending", "teams": {}},
                      "active_players": {k: list(v) for k,v in self.data["published_squads"].items()},
                      "dismissed_players": {"Alpha": [], "Beta": []}, "match_status": "pre_match"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_incomplete_report_rejected(self):
        bad = report(); bad["sections"]["venue_last_10"]["verified_records"] = []
        with self.assertRaises(ValueError): mr.validate_report(bad)

    def test_blank_player_history_is_rejected_even_when_names_match(self):
        bad = report()
        bad["sections"]["team_1_players"]["verified_records"][0]["recent_matches"] = []
        bad["sections"]["team_1_players"]["verified_records"][0]["history_verified_records"] = 0
        with self.assertRaises(ValueError):
            mr.validate_report(bad)

    def test_watchdog_starts_exactly_one_hour_before(self):
        before = datetime(2025,12,30,8,59,tzinfo=timezone.utc)
        at = datetime(2025,12,30,9,0,tzinfo=timezone.utc)
        self.assertEqual(mr.tick(self.state, before), "waiting_for_watchdog_window")
        self.assertEqual(mr.tick(self.state, at), "watchdog_active")
        self.assertTrue(self.state["watchdog_started"])

    def test_xi_is_trimmed_when_verified_but_match_goes_live_only_at_start(self):
        xi = event(self.state, {"Alpha": [f"A{i}" for i in range(11)], "Beta": [f"B{i}" for i in range(11)]})
        mr.record_official_xi(self.state, xi)
        self.assertTrue(mr.trim_at_start(self.state, datetime(2025,12,30,9,10,tzinfo=timezone.utc)))
        self.assertEqual(len(self.state["active_players"]["Alpha"]), 11)
        self.assertEqual(self.state["match_status"], "pre_match")
        self.assertFalse(mr.trim_at_start(self.state, datetime(2025,12,30,9,59,tzinfo=timezone.utc)))
        self.assertTrue(mr.trim_at_start(self.state, datetime(2025,12,30,10,0,tzinfo=timezone.utc)))
        self.assertEqual(self.state["match_status"], "live")

    def test_fixture_identity_includes_venue(self):
        other = report()
        other["match"]["venue"] = "Different Ground"
        self.assertNotEqual(mr.validate_report(self.data), mr.validate_report(other))

    def test_toss_requires_approved_official_source(self):
        toss = {"match_key": self.key, "source_url": "https://example.com/toss",
                "source_type": "official", "observed_at": "2025-12-30T09:10:00Z",
                "outcome": "Alpha won the toss and elected to bat"}
        with self.assertRaises(ValueError): mr.record_toss(self.state, toss)

    def test_official_toss_is_recorded(self):
        toss = {"match_key": self.key, "source_url": "https://www.icc-cricket.com/matches/123/scorecard",
                "source_type": "official", "observed_at": "2025-12-30T09:10:00Z",
                "outcome": "Alpha won the toss and elected to bat"}
        mr.record_toss(self.state, toss)
        self.assertEqual(self.state["toss"]["status"], "verified")
        self.assertIn("elected to bat", self.state["toss"]["outcome"])

    def test_unofficial_xi_rejected(self):
        xi = event(self.state, {"Alpha": [f"A{i}" for i in range(11)], "Beta": [f"B{i}" for i in range(11)]}, "unofficial")
        with self.assertRaises(ValueError): mr.record_official_xi(self.state, xi)

    def test_dismissal_requires_exact_xi_name_and_live_state(self):
        xi = event(self.state, {"Alpha": [f"A{i}" for i in range(11)], "Beta": [f"B{i}" for i in range(11)]})
        mr.record_official_xi(self.state, xi)
        mr.trim_at_start(self.state, datetime(2025,12,30,10,0,tzinfo=timezone.utc))
        score = event(self.state, {"Alpha": [{"name":"A0","status":"out"}], "Beta":[{"name":"B0","status":"not_out"}]}, "approved_live_scorecard")
        self.assertEqual(mr.apply_live_scorecard(self.state, score), ["A0"])
        self.assertNotIn("A0", self.state["active_players"]["Alpha"])
        self.assertFalse(mr.trim_at_start(self.state, datetime(2025,12,30,10,5,tzinfo=timezone.utc)))
        self.assertNotIn("A0", self.state["active_players"]["Alpha"])
        score["teams"]["Alpha"][0]["name"] = "Unknown"
        with self.assertRaises(ValueError): mr.apply_live_scorecard(self.state, score)

    def test_ingest_creates_monitor_owned_live_report_without_mutating_source(self):
        token = mr.safe_key(self.key)
        mr.INBOX.mkdir(parents=True, exist_ok=True)
        report_path = mr.INBOX / (token + ".json")
        report_path.write_text(__import__("json").dumps(self.data), encoding="utf-8")
        state_path, state = mr.ingest_report(report_path)
        live_path = mr.OUTPUT / token / "live_report.json"
        self.assertTrue(live_path.exists())
        rendered = __import__("json").loads(live_path.read_text(encoding="utf-8"))
        self.assertEqual(len(rendered["sections"]["team_1_players"]["verified_records"]), 15)
        self.assertEqual(rendered["monitor_room"]["match_status"], "pre_match")
        self.assertEqual(rendered["monitor_room"]["toss"]["status"], "pending")
        self.assertTrue(report_path.exists())
        self.assertTrue(state_path.exists())

    def test_reingest_squad_preview_without_xi_keeps_pending_state(self):
        token = mr.safe_key(self.key)
        mr.INBOX.mkdir(parents=True, exist_ok=True)
        report_path = mr.INBOX / (token + ".json")
        report_path.write_text(__import__("json").dumps(self.data), encoding="utf-8")
        _, first = mr.ingest_report(report_path)
        self.assertEqual(first["official_xi"]["status"], "pending")
        updated_report = report()
        updated_report["revision"] = "second"
        report_path.write_text(__import__("json").dumps(updated_report), encoding="utf-8")
        _, updated = mr.ingest_report(report_path)
        self.assertEqual(updated["official_xi"]["status"], "pending")
        self.assertEqual(len(updated["active_players"]["Alpha"]), 15)

    def test_same_fixture_final_handoff_updates_existing_preview_state(self):
        token = mr.safe_key(self.key)
        mr.INBOX.mkdir(parents=True, exist_ok=True)
        report_path = mr.INBOX / (token + ".json")
        report_path.write_text(__import__("json").dumps(self.data), encoding="utf-8")
        _, first = mr.ingest_report(report_path)
        old_digest = first["report_sha256"]
        final = report()
        final["report_stage"] = "final_xi"
        final["sections"]["team_1_players"]["verified_records"] = [player_record(f"A{i}") for i in range(11)]
        final["sections"]["team_2_players"]["verified_records"] = [player_record(f"B{i}") for i in range(11)]
        final["official_playing_xi"] = {
            "source": "https://www.icc-cricket.com/matches/123/scorecard",
            "announced_at": "2025-12-30T09:05:00Z",
            "observed_at": "2025-12-30T09:10:00Z",
            "teams": {"Alpha": [f"A{i}" for i in range(11)], "Beta": [f"B{i}" for i in range(11)]},
        }
        report_path.write_text(__import__("json").dumps(final), encoding="utf-8")
        _, updated = mr.ingest_report(report_path)
        self.assertNotEqual(updated["report_sha256"], old_digest)
        self.assertEqual(updated["official_xi"]["status"], "verified")
        self.assertEqual(len(updated["active_players"]["Alpha"]), 11)
        self.assertEqual(updated["match_status"], "pre_match")
        mr.trim_at_start(updated, datetime(2025,12,30,10,0,tzinfo=timezone.utc))
        self.assertEqual(len(updated["active_players"]["Alpha"]), 11)
        self.assertEqual(updated["match_status"], "live")

    def test_cleanup_is_match_scoped_and_removes_monitor_room_inbox_copy(self):
        token = mr.safe_key(self.key)
        for folder in (mr.STATE, mr.EVENTS, mr.CACHE, mr.OUTPUT):
            folder.mkdir(parents=True, exist_ok=True)
        (mr.STATE / (token + ".json")).write_text("{}")
        (mr.EVENTS / token).mkdir()
        mr.INBOX.mkdir(parents=True, exist_ok=True)
        original = mr.INBOX / (token + ".json")
        original.write_text("source report")
        mr.cleanup_match(self.key)
        self.assertFalse(original.exists())
        self.assertFalse((mr.STATE / (token + ".json")).exists())


if __name__ == "__main__":
    unittest.main()
