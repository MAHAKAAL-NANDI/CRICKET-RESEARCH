#!/usr/bin/env python3
"""Fail-closed Sportmonks Cricket API v2 live wicket adapter.

Resolves the exact active fixture by local date, teams and venue from livescores,
then consumes fixture balls + lineup. Only explicit balls.score.is_wicket flags
remove the exact registered XI batter. SPORTMONKS_API_TOKEN is required.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Direct `python scripts/<name>.py` execution puts scripts/, not the repo root,
# on sys.path. Add the root so shared `scripts.*` imports resolve in Actions.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
RESEARCH = ROOT / "data" / "research.json"
BASE = "https://cricket.sportmonks.com/api/v2.0"
IST = ZoneInfo("Asia/Kolkata")


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def fetch_json(path, token, params=None):
    query = dict(params or {})
    query["api_token"] = token
    url = BASE + path + "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "NandiCricketResearch/1.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError("Sportmonks API returned HTTP " + str(response.status))
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), (dict, list)):
        raise RuntimeError("Sportmonks response has no expected data object/list.")
    return payload["data"]


def relation_name(obj, *keys):
    for key in keys:
        value = obj.get(key) if isinstance(obj, dict) else None
        if isinstance(value, dict):
            value = value.get("name") or value.get("fullname") or value.get("full_name")
        if value:
            return str(value).strip()
    return ""


def relation_id(obj, direct_key, relation_key):
    value = obj.get(direct_key) if isinstance(obj, dict) else None
    if value is None and isinstance(obj, dict) and isinstance(obj.get(relation_key), dict):
        value = obj[relation_key].get("id")
    return str(value or "").strip()


def local_date(fixture):
    value = str(fixture.get("starting_at") or fixture.get("starting_at_local") or "").strip()
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=IST)
        return parsed.astimezone(IST).date().isoformat()
    except ValueError:
        return ""


def fixture_matches(fixture, target):
    date_expected = str(target.get("date") or "").strip()
    team_expected = {norm(target.get("team_1")), norm(target.get("team_2"))}
    venue_expected = norm(target.get("venue"))
    team_names = {
        norm(relation_name(fixture, "localteam", "localteam_name")),
        norm(relation_name(fixture, "visitorteam", "visitorteam_name")),
    }
    team_names.discard("")
    venue = norm(relation_name(fixture, "venue", "venue_name"))
    if not date_expected or len(team_expected) != 2 or "" in team_expected or team_names != team_expected:
        return False
    if local_date(fixture) != date_expected:
        return False
    # Country suffixes may differ; venue tokens must otherwise identify the same ground.
    if not venue_expected or not venue or not (venue == venue_expected or venue in venue_expected or venue_expected in venue):
        return False
    return fixture.get("live") is True


def resolve_fixture(livescores, target):
    if not isinstance(livescores, list):
        raise RuntimeError("Sportmonks livescores data is not a list.")
    matches = [fixture for fixture in livescores if isinstance(fixture, dict) and fixture_matches(fixture, target)]
    if len(matches) != 1:
        raise RuntimeError(f"Exact live fixture resolution returned {len(matches)} matches; refusing dismissal update.")
    fixture_id = str(matches[0].get("id") or "").strip()
    if not fixture_id.isdigit():
        raise RuntimeError("Resolved Sportmonks fixture has no numeric ID.")
    return fixture_id


def build_snapshot(fixture, research):
    target = research.get("target_match") or {}
    registered = {}
    for team in (research.get("teams") or [])[:2]:
        team_name = str(team.get("name") or "").strip()
        players = [str(player.get("name") or "").strip() for player in team.get("players", [])]
        if not team_name or len(players) != 11 or any(not name for name in players) or len({norm(n) for n in players}) != 11:
            raise RuntimeError("Registered verified XI is not exactly 11 unique named players per side.")
        registered[norm(team_name)] = {norm(name): name for name in players}
    expected_teams = {norm(target.get("team_1")), norm(target.get("team_2"))}
    if set(registered) != expected_teams or len(registered) != 2:
        raise RuntimeError("Research team names do not exactly bind to the active fixture.")

    local_name = norm(relation_name(fixture, "localteam", "localteam_name"))
    visitor_name = norm(relation_name(fixture, "visitorteam", "visitorteam_name"))
    if {local_name, visitor_name} != expected_teams:
        raise RuntimeError("Fixture team relationships mismatch the active fixture.")
    local_id = relation_id(fixture, "localteam_id", "localteam")
    visitor_id = relation_id(fixture, "visitorteam_id", "visitorteam")
    if not local_id or not visitor_id or local_id == visitor_id:
        raise RuntimeError("Sportmonks fixture has invalid team IDs.")

    lineup = fixture.get("lineup")
    balls = fixture.get("balls")
    if not isinstance(lineup, list) or not isinstance(balls, list):
        raise RuntimeError("Sportmonks fixture response lacks lineup or balls arrays.")
    provider_players = {local_name: {}, visitor_name: {}}
    for player in lineup:
        if not isinstance(player, dict):
            continue
        team_id = relation_id(player, "team_id", "team")
        team_key = local_name if team_id == local_id else visitor_name if team_id == visitor_id else ""
        player_id = str(player.get("id") or "").strip()
        fullname = str(player.get("fullname") or player.get("name") or "").strip()
        if team_key and player_id and fullname:
            provider_players[team_key][norm(fullname)] = player_id
    for team_key in expected_teams:
        if set(provider_players.get(team_key, {})) != set(registered[team_key]):
            raise RuntimeError("Sportmonks lineup does not exactly match the registered XI names.")

    player_id_to_team_name = {}
    for team_key, name_to_id in provider_players.items():
        for name_key, player_id in name_to_id.items():
            player_id_to_team_name[player_id] = (team_key, registered[team_key][name_key])

    dismissed = {norm(target.get("team_1")): set(), norm(target.get("team_2")): set()}
    for ball in balls:
        if not isinstance(ball, dict):
            continue
        score = ball.get("score")
        if not isinstance(score, dict) or score.get("is_wicket") is not True:
            continue
        batter_id = str(ball.get("batsman_id") or (ball.get("batsman") or {}).get("id") or "").strip()
        mapped = player_id_to_team_name.get(batter_id)
        if not mapped:
            raise RuntimeError("A Sportmonks wicket flag has no batter mapped to the exact registered XI.")
        team_key, player_name = mapped
        dismissed[team_key].add(norm(player_name))
    teams = []
    for team_name in (target.get("team_1"), target.get("team_2")):
        team_key = norm(team_name)
        teams.append({
            "name": str(team_name),
            "players": [{"name": name, "status": "out" if norm(name) in dismissed[team_key] else "not_out"}
                        for name in registered[team_key].values()],
        })
    return {"match_status": "live", "source": "Sportmonks Cricket API v2 fixture " + str(fixture.get("id")), "teams": teams}



def heartbeat_due(previous_checked_at, now=None, interval_minutes=15):
    """Persist provider health at a bounded cadence, not on every five-minute poll."""
    now = now or datetime.now(IST)
    try:
        previous = datetime.fromisoformat(str(previous_checked_at or "").replace("Z", "+00:00"))
        if previous.tzinfo is None or previous.utcoffset() is None:
            return True
        return now - previous.astimezone(now.tzinfo) >= timedelta(minutes=interval_minutes)
    except (TypeError, ValueError, OverflowError):
        return True


def persist_research_snapshot(research):
    """Persist valid JSON with a real trailing newline."""
    RESEARCH.write_text(
        json.dumps(research, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def main():
    token = os.getenv("SPORTMONKS_API_TOKEN", "").strip()
    if not token:
        print(json.dumps({"status": "not_configured", "provider": "Sportmonks"}))
        return 0
    if not RESEARCH.exists():
        raise RuntimeError("data/research.json not found.")
    research = json.loads(RESEARCH.read_text(encoding="utf-8"))
    target = research.get("target_match") or {}
    # A squad or an unverified Cricbuzz-discovered XI is not sufficient for
    # player-ID mapping. Skip this provider cleanly until official provenance
    # and exactly 11 unique names per side have passed the shared XI gate.
    from scripts.xi_validation import validate_official_xi
    xi_confirmed, xi_reason = validate_official_xi(research)
    if not xi_confirmed:
        result = {
            "status": "skipped",
            "provider": "Sportmonks",
            "reason": "Official playing XI is not verified for this exact fixture: " + xi_reason,
        }
        output_path = os.getenv("GITHUB_OUTPUT")
        if output_path:
            with open(output_path, "a", encoding="utf-8") as output:
                output.write("snapshot_changed=false\n")
                output.write("newly_out=[]\n")
        print(json.dumps(result, ensure_ascii=False))
        return 0
    # Resolve via live endpoint rather than hardcoding provider-specific IDs.
    livescores = fetch_json("/livescores", token, {"include": "balls,lineup,venue,localteam,visitorteam"})
    fixture_id = resolve_fixture(livescores, target)
    fixture = fetch_json("/fixtures/" + fixture_id, token, {"include": "balls,lineup,venue,localteam,visitorteam"})
    if not isinstance(fixture, dict) or str(fixture.get("id") or "") != fixture_id:
        raise RuntimeError("Sportmonks fixture-by-ID response does not match the resolved fixture.")
    if fixture.get("live") is not True or not fixture_matches(fixture, target):
        raise RuntimeError("Sportmonks fixture is no longer an exact live fixture.")
    scorecard = build_snapshot(fixture, research)
    from update_dismissals import apply_dismissals
    previous = sorted(norm(name) for name in (research.get("live_state") or {}).get("dismissed_players", []))
    previous_provider_check = (research.get("live_state") or {}).get("provider_checked_at")
    newly_out = apply_dismissals(research, scorecard, preserve_existing=True)
    current = sorted(norm(name) for name in research.get("live_state", {}).get("dismissed_players", []))
    changed = previous != current
    checked_at = datetime.now(IST)
    state = research.setdefault("live_state", {})
    state["provider_name"] = "Sportmonks Cricket API v2"
    state["provider_fixture_id"] = fixture_id
    state["provider_checked_at"] = checked_at.isoformat()
    # Keep a durable health timestamp even when there are no wickets, without
    # creating a repository commit on every five-minute poll.
    if changed or heartbeat_due(previous_provider_check, checked_at):
        persist_research_snapshot(research)
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write("snapshot_changed=" + ("true" if changed else "false") + "\n")
            output.write("newly_out=" + json.dumps(newly_out, ensure_ascii=False) + "\n")
    print(json.dumps({"provider": "Sportmonks Cricket API v2", "fixture_id": fixture_id,
                      "newly_confirmed_dismissals": newly_out, "snapshot_changed": changed,
                      "dismissed_players": research.get("live_state", {}).get("dismissed_players", [])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        print("Sportmonks dismissal poll failed safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
