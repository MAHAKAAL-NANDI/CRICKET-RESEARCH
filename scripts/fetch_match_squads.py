#!/usr/bin/env python3
"""Populate a fixture-bound published squad preview from the active competition's roster data.

This stage never claims that a season roster is a match squad or official playing XI.
Official XI confirmation is handled separately by poll_cricbuzz_playing_xi.py.
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
ALLOWED_HOSTS = {"ilt20.ae", "www.ilt20.ae"}


def fixture_key(match):
    return "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))


def valid_roster_url(url):
    parsed = urlparse(str(url or ""))
    return parsed.scheme == "https" and parsed.hostname in ALLOWED_HOSTS and parsed.path.startswith("/team/")


def normalize(name):
    return re.sub(r"\s+", " ", str(name or "").strip()).casefold()


def build_squad_preview(data, checked_at=None):
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or "").strip(), str(match.get("team_2") or "").strip()]
    if not all(expected) or expected[0].casefold() == expected[1].casefold() or not match.get("date"):
        raise ValueError("Target fixture is missing two distinct teams or a date.")

    # This collector currently supports the ILT20 roster payload already stored
    # against the active fixture. Other competitions must use their own sourced
    # adapter; never reuse the old South Africa/India hard-coded squad lists.
    competition = str(match.get("competition") or "").casefold()
    if "ilt20" not in competition:
        raise ValueError("No competition-specific published squad adapter is configured for this fixture.")

    rosters = match.get("ilt20_rosters") or {}
    urls = match.get("ilt20_roster_urls") or []
    if len(urls) != 2 or not all(valid_roster_url(url) for url in urls):
        raise ValueError("Both official ILT20 team-roster source URLs are required.")
    if len(rosters) != 2 or set(rosters) != set(expected):
        raise ValueError("Published roster team names do not exactly match the active fixture.")

    old_teams = {str(t.get("name") or ""): t for t in data.get("teams", [])}
    stamp = checked_at or datetime.now(timezone.utc).isoformat()
    teams = []
    for team_name in expected:
        names = rosters.get(team_name)
        if not isinstance(names, list) or not 11 <= len(names) <= 30:
            raise ValueError(f"{team_name}: expected 11–30 published roster names.")
        normalized = [normalize(name) for name in names]
        if any(not name for name in normalized) or len(set(normalized)) != len(normalized):
            raise ValueError(f"{team_name}: roster contains blank or duplicate names.")

        old_players = {
            normalize(p.get("name")): p
            for p in (old_teams.get(team_name, {}).get("players") or [])
            if p.get("name")
        }
        players = []
        for name in names:
            player = dict(old_players.get(normalize(name), {}))
            player.update({"name": str(name).strip(), "squad_source": urls[expected.index(team_name)]})
            player.setdefault("role", "Unspecified")
            player.setdefault("recent_matches", [])
            player.setdefault("history_required_records", 10)
            players.append(player)
        teams.append({
            "name": team_name,
            "players": players,
            "squad_source": urls[expected.index(team_name)],
            "squad_checked_at": stamp,
        })

    key = fixture_key(match)
    data["teams"] = teams
    data["squad_source"] = {
        "source": urls[0],
        "sources": urls,
        "source_name": "Official ILT20 team roster pages",
        "status": "published_squad",
        "fixture_key": key,
        "checked_at": stamp,
        "note": "Official season rosters for the two teams in this fixture; not match-specific squads and not the official playing XI.",
    }
    data["published_squads"] = {
        "source": urls[0],
        "sources": urls,
        "checked_at": stamp,
        "fixture_key": key,
        "teams": {team: list(rosters[team]) for team in expected},
    }
    return data


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    build_squad_preview(data)
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    counts = {t["name"]: len(t["players"]) for t in data["teams"]}
    print("Stored fixture-bound published roster preview (not official XI): " + json.dumps(counts))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Published squad preview unavailable: " + str(exc), file=sys.stderr)
        sys.exit(1)
