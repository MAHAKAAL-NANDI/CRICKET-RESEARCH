#!/usr/bin/env python3
"""FanCode authorized-feed adapter for verified live dismissal snapshots.

FanCode has no public developer score API documented for this repository.
This adapter consumes only an endpoint explicitly configured by the repository
owner with authorization to use it. It does not scrape FanCode webpages.

Expected JSON contract (top-level object; optional top-level "data" wrapper):
{
  "match_id": "FanCode fixture identifier",
  "date": "YYYY-MM-DD",
  "venue": "exact venue name",
  "status": "LIVE",
  "teams": [
    {"name": "Team A", "players": [{"name": "Player", "status": "out|not_out|batting|dnb"}]},
    {"name": "Team B", "players": [{"name": "Player", "status": "out|not_out|batting|dnb"}]}
  ]
}
A full registered-XI snapshot is required for both teams. All identity checks are
fail-closed; no player is removed on missing, stale, or mismatched data.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "data" / "research.json"


def normalize(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def fetch_payload(url, token):
    headers = {"Accept": "application/json", "User-Agent": "NandiCricketResearch/1.0"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError("FanCode authorized feed returned HTTP " + str(response.status))
        payload = json.loads(response.read().decode("utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        payload = payload["data"]
    if not isinstance(payload, dict):
        raise RuntimeError("FanCode feed payload is not a JSON object.")
    return payload


def validate_snapshot(payload, research):
    match = research.get("target_match") or {}
    expected_id = str(match.get("fancode_match_id") or "").strip()
    actual_id = str(payload.get("match_id") or payload.get("fixture_id") or "").strip()
    if not actual_id or (expected_id and actual_id != expected_id):
        raise RuntimeError("FanCode fixture ID is absent or does not match the configured exact fixture.")
    expected_date = str(match.get("date") or "").strip()
    actual_date = str(payload.get("date") or payload.get("match_date") or "").strip()
    if not expected_date or actual_date != expected_date:
        raise RuntimeError("FanCode fixture date is absent or mismatched.")
    expected_venue = normalize(match.get("venue"))
    actual_venue = normalize(payload.get("venue"))
    if not expected_venue or not actual_venue or expected_venue != actual_venue:
        raise RuntimeError("FanCode venue is absent or mismatched.")
    status = normalize(payload.get("status"))
    if status not in {"live", "in progress", "innings break", "innings"}:
        raise RuntimeError("FanCode status is not an explicitly recognized live state.")

    source_teams = payload.get("teams")
    if not isinstance(source_teams, list) or len(source_teams) != 2:
        raise RuntimeError("FanCode feed must contain exactly two teams.")
    expected_team_names = {normalize(match.get("team_1")), normalize(match.get("team_2"))}
    actual_team_names = {normalize(team.get("name")) for team in source_teams if isinstance(team, dict)}
    if len(expected_team_names) != 2 or actual_team_names != expected_team_names:
        raise RuntimeError("FanCode teams do not exactly match the configured fixture.")

    registered = {}
    for team in (research.get("teams") or [])[:2]:
        team_key = normalize(team.get("name"))
        registered[team_key] = {
            normalize(player.get("name")): str(player.get("name"))
            for player in team.get("players", []) if player.get("name")
        }
    if set(registered) != expected_team_names or any(len(players) != 11 for players in registered.values()):
        raise RuntimeError("Registered verified playing XIs are unavailable; refusing FanCode dismissal update.")

    normalized_teams = []
    for source_team in source_teams:
        team_key = normalize(source_team.get("name"))
        rows = source_team.get("players")
        if not isinstance(rows, list) or len(rows) != 11:
            raise RuntimeError("FanCode must provide exactly 11 player-status rows per verified XI.")
        source_names = [normalize(row.get("name")) for row in rows if isinstance(row, dict)]
        if len(source_names) != 11 or len(set(source_names)) != 11 or set(source_names) != set(registered[team_key]):
            raise RuntimeError("FanCode player rows do not exactly match the registered XI.")
        mapped = []
        for row in rows:
            status_key = normalize(row.get("status"))
            if status_key not in {"out", "not out", "batting", "did not bat", "dnb", "yet to bat"}:
                raise RuntimeError("FanCode has an unrecognized player status; refusing snapshot.")
            mapped.append({
                "name": registered[team_key][normalize(row.get("name"))],
                "status": "out" if status_key == "out" else "not_out",
            })
        normalized_teams.append({"name": source_team["name"], "players": mapped})

    return {
        "match_status": "live",
        "source": "FanCode authorized feed; fixture " + actual_id,
        "teams": normalized_teams,
    }


def main():
    url = os.getenv("FANCODE_MATCH_DATA_URL", "").strip()
    if not url:
        print(json.dumps({"status": "not_configured", "provider": "FanCode"}))
        return 0
    if not url.startswith("https://"):
        raise RuntimeError("FANCODE_MATCH_DATA_URL must use HTTPS.")
    if not RESEARCH.exists():
        raise RuntimeError("data/research.json not found.")
    research = json.loads(RESEARCH.read_text(encoding="utf-8"))
    payload = fetch_payload(url, os.getenv("FANCODE_API_TOKEN", "").strip())
    scorecard = validate_snapshot(payload, research)
    from update_dismissals import apply_dismissals
    previous = sorted(normalize(name) for name in (research.get("live_state") or {}).get("dismissed_players", []))
    newly_out = apply_dismissals(research, scorecard, preserve_existing=True)
    current = sorted(normalize(name) for name in research.get("live_state", {}).get("dismissed_players", []))
    changed = previous != current
    if changed:
        research["live_state"]["cricbuzz_match_id"] = str((research.get("target_match") or {}).get("cricbuzz_match_id") or "")
        research["live_state"]["provider_checked_at"] = datetime.now(timezone.utc).isoformat()
        RESEARCH.write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write("snapshot_changed=" + ("true" if changed else "false") + "\n")
            output.write("newly_out=" + json.dumps(newly_out, ensure_ascii=False) + "\n")
    print(json.dumps({"provider": "FanCode", "newly_confirmed_dismissals": newly_out,
                      "snapshot_changed": changed,
                      "dismissed_players": research.get("live_state", {}).get("dismissed_players", [])},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        print("FanCode dismissal poll failed safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
