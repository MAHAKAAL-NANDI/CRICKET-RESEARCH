#!/usr/bin/env python3
"""Remove the active fixture bundle only after an authoritative terminal status."""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data/research.json")
TERMINAL = ("complete", "completed", "result", "won by", "drawn", "abandoned", "no result", "match tied")


def cleanup(data):
    match = data.get("target_match") or {}
    key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    live = data.get("live_state") or {}
    status = str(live.get("match_status") or "").strip().casefold()
    source = str(live.get("status_source") or "").strip()
    if not key.strip("|") or not source or not any(token in status for token in TERMINAL):
        return False, "No verified terminal status for the active fixture; nothing deleted."
    # Match-scoped state only. Rolling form, H2H, venue samples and historical
    # player match records are shared research inputs and must survive cleanup.
    for field in (
        "target_match", "teams", "official_playing_xi", "published_squads",
        "squad_source", "live_state", "image_delivery", "image_preview_delivery",
        "report_delivery", "prematch_alert", "research_refresh",
        "research_source_map", "cricket_australia_player_history_target_key",
        "cricsheet_history_target_key",
    ):
        data.pop(field, None)
    data["last_completed_fixture_cleanup"] = {
        "fixture_key": key,
        "completed_status": status,
        "completion_source": source,
        "cleaned_at": datetime.now(timezone.utc).isoformat(),
    }
    return True, f"Removed active fixture bundle for {key}; shared historical research retained."


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    changed, message = cleanup(data)
    print(message)
    if changed:
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
