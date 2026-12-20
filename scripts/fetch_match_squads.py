#!/usr/bin/env python3
"""Validate fixture-bound published squads already stored in research.json.

This script intentionally does not embed a fixed fixture or overwrite the current
squad list with names from a different match. Official playing XI remains a
separate verified-source gate.
"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    team_names = [str(match.get("team_1") or "").strip(),
                  str(match.get("team_2") or "").strip()]
    match_date = str(match.get("date") or "").strip()
    if not all(team_names) or not match_date:
        raise SystemExit("Target fixture teams/date are missing; refusing squad validation.")

    expected_key = "|".join(team_names + [match_date])
    squad_meta = data.get("squad_source") or {}
    if squad_meta.get("fixture_key") != expected_key:
        raise SystemExit("Stored published squads do not match the exact target fixture.")

    teams = data.get("teams") or []
    by_name = {str(team.get("name") or "").strip(): team for team in teams}
    for name in team_names:
        team = by_name.get(name)
        if not team:
            raise SystemExit("Published squad is missing for " + name)
        players = team.get("players") or []
        names = [str(player.get("name") or "").strip() for player in players]
        if len(names) < 11 or any(not player_name for player_name in names):
            raise SystemExit("Published squad list is incomplete for " + name)
        if len(set(names)) != len(names):
            raise SystemExit("Duplicate player names found in squad for " + name)
        source = str(team.get("squad_source") or squad_meta.get("source") or "").strip()
        if not source.startswith("https://"):
            raise SystemExit("Sourced squad URL missing for " + name)

    print("Verified fixture-matched published squads for " + " vs ".join(team_names)
          + ". Squad names retained; no official XI is being claimed.")


if __name__ == "__main__":
    main()
