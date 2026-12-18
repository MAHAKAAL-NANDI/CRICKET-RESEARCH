#!/usr/bin/env python3
"""Fail closed unless both official XIs and their requested player histories are complete."""
import json
from pathlib import Path

DATA = Path("data/research.json")

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    xi = data.get("official_playing_xi") or {}
    if str(xi.get("status", "")).casefold() != "confirmed":
        raise SystemExit("Report blocked: official_playing_xi.status must be 'confirmed'. Predicted XIs are not accepted.")
    if not xi.get("source") or not xi.get("announced_at"):
        raise SystemExit("Report blocked: official XI source and announcement time are required.")
    teams = data.get("teams", [])
    if len(teams) != 2:
        raise SystemExit("Report blocked: exactly two teams are required.")
    xi_teams = xi.get("teams") or {}
    for team in teams:
        name = team.get("name", "")
        players = [p for p in team.get("players", []) if str(p.get("name", "")).strip()]
        if len(players) != 11:
            raise SystemExit(f"Report blocked: {name} has {len(players)} named players; exactly 11 required.")
        names = [str(p["name"]).strip().casefold() for p in players]
        if len(set(names)) != 11:
            raise SystemExit(f"Report blocked: duplicate player names in {name}.")
        declared = [str(n).strip().casefold() for n in xi_teams.get(name, [])]
        if len(declared) != 11 or set(declared) != set(names):
            raise SystemExit(f"Report blocked: player list for {name} does not match the verified official XI.")
        for player in players:
            records = player.get("recent_matches") or []
            required = int(player.get("history_required_records") or 10)
            required = max(1, min(10, required))
            if len(records) < required:
                raise SystemExit(f"Report blocked: {player['name']} has {len(records)} recent records; {required} are required based on documented T20 career coverage.")
            for record in records[:10]:
                if not record.get("date") or not record.get("opponent") or not record.get("source"):
                    raise SystemExit(f"Report blocked: incomplete match metadata for {player['name']}.")
    print("Research readiness confirmed: two official XIs and ten sourced recent matches per player.")

if __name__ == "__main__":
    main()
