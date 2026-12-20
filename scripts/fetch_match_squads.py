#!/usr/bin/env python3
"""Load published Thailand/Philippines squads for the exact scheduled fixture; not an XI claim."""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
SOURCE = "https://www.cricbuzz.com/live-cricket-scores/185801/thai-vs-phi-5th-match-thailand-t20i-tri-series-2026"
FACTS_SOURCE = "https://www.cricbuzz.com/cricket-match-facts/185801/thai-vs-phi-5th-match-thailand-t20i-tri-series-2026"
SQUADS = {
    "Thailand": [
        "Akshaykumar Yadav", "Phiriyapong Suanchuai", "Yodsak Saranonnakkun",
        "Austin Lazarus", "Chaloemwong Chatphaisan", "Satarut Rungrueang",
        "Phanuphong Thongsa", "Aruesanan Wichakam", "Chanchai Pengkumta",
        "Nopphon Senamontree", "Thanadon Buri", "Jandre Coetzee",
        "Sarawut Maliwan", "Mukesh Thakur", "Wiraphan Ngowhuad",
        "Pattarapol Jirapatananukul",
    ],
    "Philippines": [
        "Daniel Smith", "Andrew Donovan", "Nivek Tanner", "Jonathon Tuffin",
        "Josef Doctora", "Amanpreet Sirah", "Kulwinderjeet Singh",
        "Christopher Stamp", "Gurbhupinder Chohan", "Jonathan Hill",
        "Huzaifa Mohammed", "Richard Goodwin", "Hernie Ma Isorena",
        "Henry Tyler", "Kepler Lukies",
    ],
}


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    date = str(match.get("date") or "")
    if expected != ["Thailand", "Philippines"] or date != "2026-12-20":
        raise SystemExit("Fixture-specific squad data mismatch; refusing to populate.")
    teams = []
    for name in expected:
        players = [
            {"name": player, "role": "Unspecified", "recent_matches": [],
             "history_required_records": 10, "squad_source": SOURCE}
            for player in SQUADS[name]
        ]
        teams.append({
            "name": name, "players": players, "squad_source": SOURCE,
            "squad_checked_at": datetime.now(timezone.utc).isoformat(),
        })
    key = "|".join(expected + [date])
    checked = datetime.now(timezone.utc).isoformat()
    data["teams"] = teams
    data["squad_source"] = {
        "source": SOURCE, "secondary_source": FACTS_SOURCE,
        "status": "published_squad", "fixture_key": key, "checked_at": checked,
        "note": "Published squads only; not official playing XI. XI confirmation remains separately gated.",
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Stored published squads: Thailand 16, Philippines 15. These are not XI confirmations.")


if __name__ == "__main__":
    main()
