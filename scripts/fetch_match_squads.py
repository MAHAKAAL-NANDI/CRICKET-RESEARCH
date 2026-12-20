#!/usr/bin/env python3
"""Load the published WI-W vs PAK-W 3rd ODI squads; never claim an XI."""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
SOURCE = "https://www.cricbuzz.com/live-cricket-scorecard/179465/wiw-vs-pakw-3rd-odi-pakistan-women-tour-of-west-indies-2026"
SQUADS = {
    "West Indies Women": [
        "Hayley Matthews", "Chinelle Henry", "Aaliyah Alleyne",
        "Eboni Brathwaite", "Shemaine Campbelle", "Jahzara Claxton",
        "Deandra Dottin", "Afy Fletcher", "Jannillea Glasgow",
        "Realeanna Grimmond", "Shawnisha Hector", "Zaida James",
        "Mandy Mangru", "Karishma Ramharack", "Stafanie Taylor",
    ],
    "Pakistan Women": [
        "Fatima Sana", "Ayesha Zafar", "Gull Feroza", "Momina Riasat",
        "Muneeba Ali", "Najiha Alvi", "Nashra Sundhu", "Sadaf Shamas",
        "Shawaal Zulfiqar", "Sidra Amin", "Syeda Aroob Shah",
        "Tasmia Rubab", "Tuba Hassan", "Umm-e-Hani", "Waheeda Akhtar",
    ],
}


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    if expected != ["West Indies Women", "Pakistan Women"] or str(match.get("date") or "") != "2026-12-20" or str(match.get("format") or "").upper() not in {"ODI", "WODI"}:
        raise SystemExit("Fixture-specific WI-W/PAK-W ODI squad data mismatch; refusing to populate.")
    key = "|".join(expected + [str(match.get("date") or "")])
    checked = datetime.now(timezone.utc).isoformat()
    teams = []
    for name in expected:
        players = [
            {"name": player, "role": "Unspecified", "recent_matches": [],
             "history_required_records": 10, "squad_source": SOURCE}
            for player in SQUADS[name]
        ]
        teams.append({"name": name, "players": players, "squad_source": SOURCE, "squad_checked_at": checked})
    data["teams"] = teams
    data["squad_source"] = {
        "source": SOURCE, "status": "published_match_squads", "fixture_key": key,
        "checked_at": checked,
        "note": "Fixture-specific published squad lists; not the official playing XI."
    }
    data["published_squads"] = {
        "source": SOURCE, "status": "published_match_squads", "fixture_key": key,
        "checked_at": checked, "teams": SQUADS
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Stored published squads: 15 West Indies Women and 15 Pakistan Women. Official XI remains unconfirmed.")


if __name__ == "__main__":
    main()
