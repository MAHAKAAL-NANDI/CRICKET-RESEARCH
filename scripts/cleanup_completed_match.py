#!/usr/bin/env python3
"""Purge all fixture-linked research after an exact Cricbuzz terminal status."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

DATA = Path("data/research.json")
TERMINAL = {"complete", "completed", "result", "match tied", "tied", "drawn",
            "abandoned", "no result", "cancelled", "canceled"}


def normalize(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def fixture_token(fixture_key):
    return hashlib.sha256(str(fixture_key).encode("utf-8")).hexdigest()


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
        bool(key.strip("|")) and bool(match_id) and polled_id == match_id
        and source == expected_source and status == "completed"
        and provider_status in TERMINAL
    )
    if not verified:
        return False, "No exact, fixture-bound Cricbuzz terminal status; nothing deleted."

    token = fixture_token(key)
    # Do not retain match details, player histories, scores, source URLs,
    # Betfair volume, or reusable match research after terminal cleanup.
    data.clear()
    data["last_completed_fixture_cleanup"] = {
        "fixture_token": token,
        "cleaned_at": datetime.now(timezone.utc).isoformat(),
    }
    return True, "Purged all fixture-linked research; only an opaque repeat-delivery token remains."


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
