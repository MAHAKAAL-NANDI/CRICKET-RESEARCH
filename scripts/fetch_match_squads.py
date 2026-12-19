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

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    if expected != ["Perth Scorchers", "Hobart Hurricanes"] or str(match.get("date") or "") != "2026-12-20" or str(match.get("format") or "").upper() != "T20":
        raise SystemExit("BBL match-squad data does not match the saved target fixture; refusing to populate.")
    now = datetime.now(timezone.utc).isoformat()
    teams = []
    for name in expected:
        names = SQUADS.get(name)
        if not names:
            raise SystemExit("No published match squad available for " + name)
        players = [
            {"name": player, "role": "Unspecified", "recent_matches": [],
             "history_required_records": 10, "squad_source": SOURCE}
            for player in names
        ]
        teams.append({"name": name, "players": players, "squad_source": SOURCE, "squad_checked_at": now})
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
