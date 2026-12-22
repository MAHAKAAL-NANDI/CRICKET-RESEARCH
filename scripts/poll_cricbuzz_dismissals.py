#!/usr/bin/env python3
"""Poll Cricbuzz's public, unofficial match-centre endpoints for confirmed dismissals.

This is an experimental personal-use adapter. Cricbuzz does not publish this API;
the endpoint and payload may change or become unavailable without notice.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "data" / "research.json"
BASE = "https://www.cricbuzz.com/api/mcenter"


def fetch_json(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
            "Accept": "application/json,text/plain,*/*",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} from Cricbuzz")
        return json.loads(response.read().decode("utf-8"))


def dig(obj, *path):
    for key in path:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def extract_status(live_payload):
    candidates = [
        dig(live_payload, "matchHeader", "state"),
        dig(live_payload, "matchHeader", "status"),
        live_payload.get("status") if isinstance(live_payload, dict) else None,
    ]
    for value in candidates:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""

def normalize_team(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def extract_team_names(live_payload):
    header = live_payload.get("matchHeader") if isinstance(live_payload, dict) else {}
    if not isinstance(header, dict):
        return set()
    names = set()
    for side in ("team1", "team2"):
        team = header.get(side)
        if isinstance(team, dict):
            name = team.get("name") or team.get("teamName") or team.get("shortName")
        else:
            name = team if isinstance(team, str) else None
        if name:
            names.add(normalize_team(name))
    return names


def fixture_matches_payload(match, live_payload):
    expected = {normalize_team(match.get("team_1")), normalize_team(match.get("team_2"))}
    expected.discard("")
    return len(expected) == 2 and extract_team_names(live_payload) == expected


def is_terminal_status(status):
    """Accept only explicit terminal provider states, never substring matches."""
    value = re.sub(r"[^a-z0-9]+", " ", str(status or "").casefold()).strip()
    return value in {
        "complete", "completed", "result", "match tied", "tied",
        "drawn", "abandoned", "no result", "cancelled", "canceled",
    }


def bind_live_snapshot(research, match_id):
    """Bind the confirmed live dismissal snapshot to this exact Cricbuzz fixture."""
    state = research.setdefault("live_state", {})
    state["match_id"] = str(match_id)
    state["match_status"] = "live"
    return state


def is_live_status(status):
    value = re.sub(r"[^a-z0-9]+", " ", str(status or "").casefold()).strip()
    if is_terminal_status(value):
        return False
    return value in {"live", "innings break", "in progress", "stumps", "innings", "day 1", "day 2", "day 3", "day 4", "day 5"} or value.startswith(("live ", "need ", "opt "))


def scorecard_teams(payload):
    """Convert Cricbuzz scoreCard innings data to normalized team/player entries."""
    result = {}
    scorecards = payload.get("scoreCard") or payload.get("scorecard") or []
    if isinstance(scorecards, dict):
        scorecards = scorecards.get("scoreCard") or scorecards.get("inningsScoreList") or []
    if not isinstance(scorecards, list):
        raise RuntimeError("Unexpected Cricbuzz scorecard shape: scoreCard is not a list")

    for innings in scorecards:
        batting = innings.get("batTeamDetails") or {}
        team_name = batting.get("batTeamName") or batting.get("batTeamShortName") or ""
        batsmen = batting.get("batsmenData") or {}
        if isinstance(batsmen, list):
            entries = batsmen
        elif isinstance(batsmen, dict):
            entries = list(batsmen.values())
        else:
            entries = []
        if not team_name:
            team_name = innings.get("batTeamName") or ""
        if not team_name:
            continue
        bucket = result.setdefault(team_name, {})
        for batter in entries:
            if not isinstance(batter, dict):
                continue
            name = batter.get("batName") or batter.get("name") or batter.get("playerName")
            out_desc = batter.get("outDesc") or batter.get("dismissal") or ""
            description = str(out_desc).strip().casefold()
            confirmed = bool(description) and description not in {
                "not out", "did not bat", "dnb", "yet to bat"
            } and "retired hurt" not in description
            if name and confirmed:
                bucket[name] = {"name": name, "status": "out"}

        # Cricbuzz scorecards expose the innings wicket total separately from
        # batter rows. Reject contradictory snapshots instead of removing too
        # many players from the active list.
        score_details = innings.get("scoreDetails") or {}
        wicket_value = score_details.get("wickets", score_details.get("wkts"))
        if wicket_value is not None:
            try:
                wicket_total = int(wicket_value)
            except (TypeError, ValueError):
                raise RuntimeError("Cricbuzz scorecard has an invalid innings wicket total")
            if wicket_total < len(bucket):
                raise RuntimeError(
                    f"Cricbuzz dismissal rows ({len(bucket)}) exceed innings wickets ({wicket_total}) "
                    f"for {team_name}; refusing this snapshot"
                )
    if len(result) < 2:
        raise RuntimeError("Cricbuzz scorecard did not contain both batting teams; refusing partial snapshot")
    return [{"name": team, "players": list(players.values())}
            for team, players in result.items()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--match-id", default=os.getenv("CRICBUZZ_MATCH_ID", "").strip())
    args = parser.parse_args()
    if not args.match_id or not re.fullmatch(r"\d{4,}", args.match_id):
        raise SystemExit("Set CRICBUZZ_MATCH_ID repository variable or pass --match-id.")
    if not RESEARCH.exists():
        raise SystemExit("data/research.json not found")

    live = fetch_json(f"{BASE}/comm/{args.match_id}")
    status = extract_status(live)
    research = json.loads(RESEARCH.read_text(encoding="utf-8"))
    match = research.get("target_match") or {}
    configured_id = str(match.get("cricbuzz_match_id") or "").strip()
    # A repository variable/manual input may supply the active match ID, but it
    # is bound to this fixture only after Cricbuzz's own team names match exactly.
    if configured_id and configured_id != args.match_id:
        print("Configured Cricbuzz ID differs from the active fixture; no changes made.")
        return 0
    if not fixture_matches_payload(match, live):
        print("Cricbuzz team names do not exactly match the active fixture; no changes made.")
        return 0
    if not configured_id:
        match["cricbuzz_match_id"] = args.match_id
    terminal = is_terminal_status(status)
    if terminal:
        from datetime import datetime, timezone
        research["target_match"] = match
        research["live_state"] = {
            **(research.get("live_state") or {}),
            "match_status": "completed",
            "provider_status": status,
            "cricbuzz_match_id": args.match_id,
            "status_source": f"{BASE}/comm/{args.match_id}",
            "status_checked_at": datetime.now(timezone.utc).isoformat(),
        }
        RESEARCH.write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Authoritative terminal status recorded for the exact team-matched active fixture.")
        return 0
    if not is_live_status(status):
        print(json.dumps({"status": "not_live_or_unrecognized", "provider_status": status}))
        return 0

    scorecard = fetch_json(f"{BASE}/scorecard/{args.match_id}")
    teams = scorecard_teams(scorecard)
    if not teams:
        raise RuntimeError("Cricbuzz scorecard contained no recognizable batting innings; no changes made.")

    normalized = {
        "match_status": "live",
        "source": f"Cricbuzz public match-centre scorecard {args.match_id}",
        "teams": teams,
    }
    # The script directory is on sys.path when this file is executed directly.
    from update_dismissals import apply_dismissals

    research["target_match"] = match
    previous_dismissals = sorted(
        str(name).casefold() for name in (research.get("live_state") or {}).get("dismissed_players", [])
    )
    newly_out = apply_dismissals(research, normalized)
    bind_live_snapshot(research, args.match_id)
    current_dismissals = sorted(
        str(name).casefold() for name in research.get("live_state", {}).get("dismissed_players", [])
    )
    snapshot_changed = previous_dismissals != current_dismissals
    # Persist both new wickets and corrections/restorations from a complete snapshot.
    if snapshot_changed:
        RESEARCH.write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write("newly_out=" + json.dumps(newly_out, ensure_ascii=False) + "\n")
            output.write("snapshot_changed=" + ("true" if snapshot_changed else "false") + "\n")
    print(json.dumps({
        "provider": "Cricbuzz unofficial public endpoints",
        "match_id": args.match_id,
        "provider_status": status,
        "newly_confirmed_dismissals": newly_out,
        "all_removed_players": research.get("live_state", {}).get("dismissed_players", []),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        print(f"Cricbuzz dismissal poll failed safely: {exc}", file=sys.stderr)
        sys.exit(1)
