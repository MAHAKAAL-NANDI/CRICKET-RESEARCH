#!/usr/bin/env python3
"""Populate the published match squads for the current BBL fixture; never claim these are the playing XIs."""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
SOURCE = "https://www.cricket.com.au/news/4625926/copy-big-bash-league-bbl16-match-preview-venue-team-news-how-to-watch-broadcast-get-tickets"
SQUADS = {
    "Perth Scorchers": [
        "Ashton Turner", "Ashton Agar", "Mahli Beardman", "Cooper Connolly",
        "Zak Crawley", "Joel Curtis", "Aneurin Donald", "Albert Esterhuysen",
        "Aaron Hardie", "Calvin Harrison", "Will Malajczuk", "Mitch Marsh",
        "Lance Morris", "Jhye Richardson",
    ],
    "Hobart Hurricanes": [
        "Ben McDermott", "Marcus Bean", "Iain Carlisle", "Nikhil Chaudhary",
        "Tim David", "Cameron Gannon", "Nick Hobson", "Shai Hope",
        "Rishad Hossain", "Will Prestwidge", "Billy Stanlake", "Tim Ward",
        "Beau Webster", "Adam Zampa",
    ],
}

ROLE_BY_TEAM = {
    "Perth Scorchers": {
        "Batsman": ["Zak Crawley", "Joel Curtis", "Aneurin Donald", "Will Malajczuk"],
        "All-Rounder": ["Ashton Turner", "Ashton Agar", "Cooper Connolly", "Albert Esterhuysen", "Aaron Hardie", "Mitch Marsh"],
        "Bowler": ["Mahli Beardman", "Calvin Harrison", "Lance Morris", "Jhye Richardson"],
    },
    "Hobart Hurricanes": {
        "Batsman": ["Ben McDermott", "Tim David", "Nick Hobson", "Shai Hope", "Tim Ward"],
        "All-Rounder": ["Nikhil Chaudhary", "Will Prestwidge", "Beau Webster"],
        "Bowler": ["Marcus Bean", "Iain Carlisle", "Cameron Gannon", "Rishad Hossain", "Billy Stanlake", "Adam Zampa"],
    },
}

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    if expected != ["Perth Scorchers", "Hobart Hurricanes"] or str(match.get("date") or "") != "2026-12-20" or str(match.get("format") or "").upper() != "T20":
        raise SystemExit("BBL match-squad data does not match the saved target fixture; refusing to populate.")
    now = datetime.now(timezone.utc).isoformat()
    # Preserve research already collected for the same named players. The old
    # implementation rebuilt every player with an empty recent_matches list,
    # silently erasing Cricsheet/Statsguru work on every workflow run.
    prior_teams = {
        str(team.get("name") or ""): team
        for team in data.get("teams", [])
        if isinstance(team, dict)
    }
    teams = []
    for name in expected:
        names = SQUADS.get(name)
        if not names:
            raise SystemExit("No published match squad available for " + name)
        prior_team = prior_teams.get(name, {})
        prior_players = {
            " ".join(str(player.get("name") or "").casefold().split()): player
            for player in prior_team.get("players", [])
            if isinstance(player, dict) and player.get("name")
        }
        players = []
        for player_name in names:
            prior = prior_players.get(" ".join(player_name.casefold().split()), {})
            players.append({
                **prior,
                "name": player_name,
                "role": next((role for role, names_for_role in ROLE_BY_TEAM.get(name, {}).items() if player_name in names_for_role), prior.get("role") or "Unspecified"),
                "recent_matches": prior.get("recent_matches") or [],
                "history_required_records": int(prior.get("history_required_records", 10)),
                "squad_source": SOURCE,
            })
        teams.append({
            **prior_team,
            "name": name,
            "players": players,
            "squad_source": SOURCE,
            "squad_checked_at": now,
        })
    key = "|".join(expected + [str(match.get("date") or "")])
    data["teams"] = teams
    data["squad_source"] = {
        "source": SOURCE, "status": "published_match_squads",
        "fixture_key": key, "checked_at": now,
        "note": "Published match squads only; these are not the official playing XIs. Final report must retain only the 11 players confirmed by first-party XI evidence."
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Stored published match squads: 14 Perth Scorchers and 14 Hobart Hurricanes. Official XI remains separately gated.")

if __name__ == "__main__":
    main()
