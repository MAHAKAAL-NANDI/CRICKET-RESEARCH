#!/usr/bin/env python3
"""Populate target fixture squads from Cricket Australia's published match preview.

This is squad-level data, not a Playing XI declaration. The separate XI gate
remains strict and is only allowed to narrow the report at the ten-minute cutoff.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
SOURCE = "https://www.cricket.com.au/news/4625523/copy-big-bash-league-bbl16-match-preview-venue-team-news-how-to-watch-broadcast-get-tickets"

# Squad lists from Cricket Australia's fixture preview, published for this match.
SQUADS = {
    "Sydney Thunder": [
        "David Warner", "Tom Andrews", "Cameron Bancroft", "James Bazley",
        "Sam Billings", "Trent Boult", "Hugo Burdon", "Lockie Ferguson",
        "Matthew Gilkes", "Chris Green", "Sam Konstas", "Nic Maddinson",
        "Daniel Sams", "Tanveer Sangha",
    ],
    "Sydney Sixers": [
        "Jack Edwards", "Sean Abbott", "Jafer Chohan", "Joel Davies",
        "Ollie Davies", "Ben Dwarshuis", "Hayden Kerr", "Bryce Jackson",
        "Fergus O'Neill", "Josh Philippe", "Jake Scott", "Tim Seifert",
        "Lachy Shaw", "Jordan Silk",
    ],
}

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    if expected != ["Sydney Thunder", "Sydney Sixers"] or str(match.get("date") or "") != "2026-12-19":
        raise SystemExit("This fixture-specific squad source does not match target_match; refusing to populate.")
    teams = data.setdefault("teams", [])
    for name in expected:
        if name not in SQUADS:
            raise SystemExit("No sourced squad list for " + name)
        team = next((t for t in teams if str(t.get("name") or "") == name), None)
        if team is None:
            team = {"name": name, "players": []}
            teams.append(team)
        existing = {str(p.get("name") or "").strip().casefold(): p for p in team.get("players", [])}
        new_players = []
        for player_name in SQUADS[name]:
            player = existing.get(player_name.casefold(), {"name": player_name, "role": "Batsmen", "recent_matches": []})
            player["name"] = player_name
            player.setdefault("role", "Batsmen")
            player.setdefault("recent_matches", [])
            player.setdefault("history_required_records", 10)
            player.setdefault("squad_source", SOURCE)
            new_players.append(player)
        team["players"] = new_players
        team["squad_source"] = SOURCE
        team["squad_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["squad_source"] = {
        "source": SOURCE,
        "status": "published_squad",
        "fixture_key": "|".join(expected + [str(match.get("date") or "")]),
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "note": "These are full squads from the Cricket Australia match preview, not official playing XIs."
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    print("Saved full published squads: " + ", ".join(f"{name} {len(SQUADS[name])}" for name in expected))
if __name__ == "__main__":
    main()
