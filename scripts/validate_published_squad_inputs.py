#!/usr/bin/env python3
"""Validate the exact published squad roster already supplied in data/fixture.json."""
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "data" / "fixture.json"

TEAM_OFFICIAL_HOSTS = {
    "sydney thunder": {"sydneythunder.com.au", "www.sydneythunder.com.au"},
    "perth scorchers": {"perthscorchers.com.au", "www.perthscorchers.com.au"},
}


def host(url):
    parsed = urlsplit(str(url or ""))
    return (parsed.hostname or "").casefold() if parsed.scheme == "https" else ""


def main():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    target = fixture.get("target_match") or {}
    teams = [str(target.get("team_1") or "").strip(), str(target.get("team_2") or "").strip()]
    if len(teams) != 2 or not all(teams) or teams[0] == teams[1]:
        raise SystemExit("Published squad validation blocked: fixture must identify two distinct teams.")
    if fixture.get("squad_source_status") != "published_squads_verified":
        raise SystemExit("Published squad validation blocked: fixture is not marked published_squads_verified.")
    if host(fixture.get("squad_source")) not in {"cricket.com.au", "www.cricket.com.au"}:
        raise SystemExit("Published squad validation blocked: common squad source is not Cricket Australia.")
    squads = fixture.get("squads") or {}
    sources = fixture.get("squad_sources") or {}
    for team in teams:
        roster = [str(name).strip() for name in squads.get(team, []) if str(name).strip()]
        if len(roster) != 14 or len({name.casefold() for name in roster}) != 14:
            raise SystemExit(f"Published squad validation blocked: {team} must have exactly 14 unique published names; found {len(roster)}.")
        source_host = host(sources.get(team))
        if source_host not in TEAM_OFFICIAL_HOSTS.get(team.casefold(), set()):
            raise SystemExit(f"Published squad validation blocked: {team} lacks its own official team-source URL.")
        print(f"{team}: 14/14 unique published players; source={sources[team]}")
    print("PUBLISHED SQUAD INPUTS: VERIFIED — using the fixture's independently sourced team rosters.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
