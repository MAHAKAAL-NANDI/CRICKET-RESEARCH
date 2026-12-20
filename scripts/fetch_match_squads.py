#!/usr/bin/env python3
"""Load the published WI-W vs PAK-W 3rd ODI squads; never claim an XI."""
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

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


def valid_announcement_timestamp(value):
    try:
        stamp = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
        return stamp.tzinfo is not None and stamp.utcoffset() is not None and stamp.astimezone(timezone.utc) <= datetime.now(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return False


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    if expected != ["West Indies Women", "Pakistan Women"] or str(match.get("date") or "") != "2026-12-20" or str(match.get("format") or "").upper() not in {"ODI", "WODI"}:
        raise SystemExit("Fixture-specific WI-W/PAK-W ODI squad data mismatch; refusing to populate.")
    key = "|".join(expected + [str(match.get("date") or "")])
    official = data.get("official_playing_xi") or {}
    official_teams = official.get("teams") or {}
    parsed_source = urlparse(str(official.get("source") or ""))
    source_host = (parsed_source.hostname or "").casefold().rstrip(".")
    approved_hosts = ("windiescricket.com", "pcb.com.pk", "icc-cricket.com", "ilt20.ae", "gulfgiants.com", "dubaicapitals.com", "cricket.com.au", "perthscorchers.com.au", "hobarthurricanes.com.au")
    source_is_official = parsed_source.scheme == "https" and any(source_host == host or source_host.endswith("." + host) for host in approved_hosts)
    official_provenance_valid = (
        official.get("target_match_key") == key
        and source_is_official
        and valid_announcement_timestamp(official.get("announced_at"))
    )
    xi_confirmed = official.get("status") == "confirmed" and official_provenance_valid
    if official.get("status") == "confirmed" and not official_provenance_valid:
        data["official_playing_xi_candidate"] = {**official, "status": "candidate_unverified", "note": "Third-party source is not accepted as first-party XI evidence."}
        data["official_playing_xi"] = {"status": "unconfirmed", "target_match_key": key, "source": None, "announced_at": None, "teams": {}, "note": "Waiting for official first-party XI evidence."}
    team_players = {}
    if xi_confirmed:
        for name in expected:
            names = [str(p).strip() for p in (official_teams.get(name) or []) if str(p).strip()]
            if len(names) != 11 or len({p.casefold() for p in names}) != 11:
                raise SystemExit("Confirmed XI is malformed for " + name + "; refusing to restore the 15-player squad.")
            team_players[name] = names
    else:
        team_players = SQUADS
    checked = datetime.now(timezone.utc).isoformat()
    previous_key = str((data.get("squad_source") or {}).get("fixture_key") or "")
    same_fixture = previous_key == key
    previous_players = {}
    if same_fixture:
        for old_team in data.get("teams", []) or []:
            team_name = str(old_team.get("name") or "")
            for old_player in old_team.get("players", []) or []:
                previous_players[(team_name, str(old_player.get("name") or ""))] = old_player
    teams = []
    for name in expected:
        players = []
        for player in team_players[name]:
            old_player = previous_players.get((name, player), {})
            record = {
                "name": player,
                "role": old_player.get("role") or "Unspecified",
                "recent_matches": list(old_player.get("recent_matches") or []) if same_fixture else [],
                "history_required_records": int(old_player.get("history_required_records") or 10) if same_fixture else 10,
                "squad_source": SOURCE,
            }
            if same_fixture:
                for field in ("cricsheet_canonical_name", "history_status", "history_sources_checked", "history_checked_at", "history_target_records", "history_verified_records"):
                    if old_player.get(field) not in (None, "", []):
                        record[field] = old_player[field]
            players.append(record)
        teams.append({"name": name, "players": players, "squad_source": SOURCE, "squad_checked_at": checked})
    data["teams"] = teams
    data["squad_source"] = {
        "source": (official.get("source") if xi_confirmed else SOURCE),
        "status": ("official_playing_xi" if xi_confirmed else "published_match_squads"),
        "fixture_key": key, "checked_at": checked,
        "note": ("Exact XI retained after first-party announcement verification." if xi_confirmed else "Fixture-specific published squad lists; not the official playing XI.")
    }
    data["published_squads"] = {
        "source": SOURCE, "status": "published_match_squads", "fixture_key": key,
        "checked_at": checked, "teams": SQUADS
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if xi_confirmed:
        print("Retained confirmed official XI: 11 West Indies Women and 11 Pakistan Women; squad extras removed.")
    else:
        print("Stored published squads: 15 West Indies Women and 15 Pakistan Women. Official XI remains unconfirmed.")


if __name__ == "__main__":
    main()
