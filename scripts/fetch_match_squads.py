#!/usr/bin/env python3
"""Discover the next fixture from OpenCricket; import only provider-published squads.

Fixtures and match detail require the OpenCricket Developer plan. This collector
never falls back to hard-coded teams, dates, or player names. Published squads
are explicitly kept separate from the official playing XI gate.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
BASE = "https://opencricketapi.com/v1"
UA = "Nandi-Cricket-Research/2.0"


def api_get(path, params=None):
    key = os.environ.get("OPENCRICKET_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OPENCRICKET_API_KEY is missing; add it as a GitHub Actions secret.")
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={"Authorization": "Bearer " + key, "Accept": "application/json", "User-Agent": UA},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
            plan = response.headers.get("X-Plan", "")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:400]
        if exc.code == 403:
            raise RuntimeError("OpenCricket /fixtures requires Developer plan; current key cannot discover upcoming fixtures. " + body)
        raise RuntimeError("OpenCricket API HTTP " + str(exc.code) + ": " + body)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), (dict, list)):
        raise RuntimeError("OpenCricket returned an unexpected response envelope.")
    return payload, plan


def main():
    now = datetime.now(timezone.utc)
    start_date = now.date()
    end_date = start_date + timedelta(days=13)
    fixtures_payload, plan = api_get("/fixtures", {
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
    })
    fixtures = fixtures_payload["data"]
    upcoming = []
    for fixture in fixtures:
        if not isinstance(fixture, dict) or fixture.get("state") != "pre":
            continue
        try:
            kickoff = datetime.fromisoformat(str(fixture["start"]).replace("Z", "+00:00"))
            if kickoff.tzinfo is None:
                kickoff = kickoff.replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
        if kickoff.astimezone(timezone.utc) > now and fixture.get("id"):
            upcoming.append((kickoff, fixture))
    if not upcoming:
        raise RuntimeError("OpenCricket returned no future fixtures in the next 14 days; refusing to reuse stale match data.")
    kickoff, fixture = min(upcoming, key=lambda item: item[0])
    detail_payload, _ = api_get("/matches/" + urllib.parse.quote(str(fixture["id"]), safe=""))
    detail = detail_payload["data"]
    teams = detail.get("teams") or []
    squads = detail.get("squads") or {}
    if len(teams) != 2:
        raise RuntimeError("Selected fixture detail does not contain exactly two teams.")
    result_teams = []
    for team in teams:
        team_id, team_name = str(team.get("id") or ""), str(team.get("name") or "")
        raw_players = squads.get(team_id) or []
        if not team_id or not team_name or not raw_players:
            raise RuntimeError("Provider has not published a squad for " + (team_name or team_id or "an unknown team") + "; no stale squad fallback allowed.")
        players = []
        seen = set()
        for player in raw_players:
            name = str(player.get("name") or "").strip()
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                players.append({
                    "name": name, "role": "Unspecified", "recent_matches": [],
                    "history_required_records": 10, "squad_source": "OpenCricket match detail"
                })
        if not players:
            raise RuntimeError("Published squad for " + team_name + " contains no usable player names.")
        result_teams.append({
            "name": team_name, "players": players,
            "squad_source": "OpenCricket match detail",
            "squad_checked_at": now.isoformat()
        })
    local_kickoff = kickoff.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
    team_names = [team["name"] for team in result_teams]
    match_date = local_kickoff.date().isoformat()
    match_key = "|".join(team_names + [match_date])
    source_url = "https://opencricketapi.com/v1/matches/" + str(fixture["id"])
    data = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {}
    old_xi = data.get("official_playing_xi") or {}
    if old_xi.get("target_match_key") != match_key:
        data["official_playing_xi"] = {
            "status": "unconfirmed", "target_match_key": match_key,
            "source": None, "teams": {},
            "retrieval_provider": "Awaiting official XI announcement"
        }
    data["target_match"] = {
        "team_1": team_names[0], "team_2": team_names[1],
        "date": match_date, "time": local_kickoff.strftime("%H:%M IST"),
        "venue": str(fixture.get("venue") or detail.get("venue", {}).get("name") or "Venue not published"),
        "competition": str((fixture.get("competition") or {}).get("name") or detail.get("event_name") or "Competition not published"),
        "format": str(fixture.get("format") or detail.get("format") or ""),
        "opencricket_match_id": str(fixture["id"]),
        "sources": [source_url]
    }
    data["teams"] = result_teams
    data["squad_source"] = {
        "source": source_url, "status": "published_match_squads",
        "fixture_key": match_key, "checked_at": now.isoformat(),
        "provider_plan": plan or "not reported",
        "note": "Provider-published squads only; not official playing XI. XI confirmation remains separately gated."
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Selected next fixture: " + " vs ".join(team_names) + " on " + match_date)
    print("Stored provider-published squads: " + ", ".join(str(len(t["players"])) for t in result_teams))
    print("Official XI remains unconfirmed until independently verified.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("Dynamic fixture/squad discovery blocked safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
