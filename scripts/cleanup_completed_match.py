#!/usr/bin/env python3
"""Remove the active fixture bundle only after an exact Cricbuzz terminal status."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data/research.json")
TERMINAL = {
    "complete", "completed", "result", "match tied", "tied",
    "drawn", "abandoned", "no result", "cancelled", "canceled",
}


def normalize(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def cleanup(data):
    match = data.get("target_match") or {}
    key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    live = data.get("live_state") or {}
    status = normalize(live.get("match_status"))
    provider_status = normalize(live.get("provider_status"))
    match_id = str(match.get("cricbuzz_match_id") or "").strip()
    polled_id = str(live.get("cricbuzz_match_id") or "").strip()
    source = str(live.get("status_source") or "").strip()
    expected_source = f"https://www.cricbuzz.com/api/mcenter/comm/{match_id}"
    verified = (
        bool(key.strip("|"))
        and bool(match_id)
        and polled_id == match_id
        and source == expected_source
        and status == "completed"
        and provider_status in TERMINAL
    )
    if not verified:
        return False, "No exact, fixture-bound Cricbuzz terminal status; nothing deleted."

    # Remove only active fixture state. Reusable player histories, rolling form,
    # H2H and venue samples remain available for future fixtures.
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
        "completed_status": provider_status,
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
    output_path = __import__("os").environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write("cleaned=" + ("true" if changed else "false") + "\n")


if __name__ == "__main__":
    main()
