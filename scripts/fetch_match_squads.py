#!/usr/bin/env python3
"""Load the next fixture's published squads from data/fixture.json; never claim an XI.

Without a filled fixture.json the built-in WI-W v PAK-W fixture is the only fallback.
"""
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


FIXTURE_BOUND = (
    "h2h_last_5", "venue_last_10_matches", "same_ground_last_5", "selected_fixture",
    "official_playing_xi", "official_playing_xi_candidate", "live_state",
    "image_delivery", "image_preview_delivery", "report_delivery",
    "prematch_alert", "research_refresh",
)


def fixture_key(match):
    return "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))


def load_fixture():
    """Return data/fixture.json if it names a match, else None. Fail on bad input."""
    path = DATA.with_name("fixture.json")
    if not path.is_file():
        return None
    fixture = json.loads(path.read_text(encoding="utf-8"))
    match = fixture.get("target_match") or {}
    if not match.get("team_1") and not match.get("team_2"):
        return None
    missing = [k for k in ("team_1", "team_2", "date", "time", "venue", "format") if not str(match.get(k) or "").strip()]
    if missing:
        raise SystemExit("fixture.json is missing: " + ", ".join(missing))
    try:
        datetime.strptime(match["date"] + " " + match["time"].split()[0], "%Y-%m-%d %H:%M")
    except ValueError:
        raise SystemExit("fixture.json needs date as YYYY-MM-DD and time as HH:MM IST.")
    source = urlparse(str(fixture.get("squad_source") or ""))
    if source.scheme != "https" or not source.netloc:
        raise SystemExit("fixture.json squad_source must be an https URL.")
    squads = fixture.get("squads") or {}
    for team in (match["team_1"], match["team_2"]):
        names = [str(n).strip() for n in squads.get(team) or [] if str(n).strip()]
        if not 11 <= len(names) <= 30 or len({n.casefold() for n in names}) != len(names):
            raise SystemExit(f"fixture.json needs 11-30 distinct players for {team}.")
    return fixture


def activate(data, fixture):
    """Point research data at the fixture, dropping the previous fixture's sections."""
    match = fixture["target_match"]
    current = data.get("target_match") or {}
    if fixture_key(current) != fixture_key(match):
        for field in FIXTURE_BOUND:
            data.pop(field, None)
        current = {}
    data["target_match"] = {**current, **match}


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    source_url, squad_lists = SOURCE, SQUADS
    fixture = load_fixture()
    if fixture:
        completed = (data.get("last_completed_fixture_cleanup") or {}).get("fixture_key")
        if fixture_key(fixture["target_match"]) == completed:
            print("fixture.json still names the completed match; add the next one.")
            return
        activate(data, fixture)
        source_url = fixture["squad_source"]
        squad_lists = {
            team: [str(n).strip() for n in fixture["squads"][team] if str(n).strip()]
            for team in (fixture["target_match"]["team_1"], fixture["target_match"]["team_2"])
        }
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    legacy = expected == ["West Indies Women", "Pakistan Women"] and str(match.get("date") or "") == "2026-12-20" and str(match.get("format") or "").upper() in {"ODI", "WODI"}
    if not fixture and not legacy:
        raise SystemExit("No squads for this target; fill in data/fixture.json.")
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
        team_players = squad_lists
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
                "squad_source": source_url,
            }
            if same_fixture:
                for field in ("cricsheet_canonical_name", "history_status", "history_sources_checked", "history_checked_at", "history_target_records", "history_verified_records"):
                    if old_player.get(field) not in (None, "", []):
                        record[field] = old_player[field]
            players.append(record)
        teams.append({"name": name, "players": players, "squad_source": source_url, "squad_checked_at": checked})
    data["teams"] = teams
    data["squad_source"] = {
        "source": (official.get("source") if xi_confirmed else source_url),
        "status": ("official_playing_xi" if xi_confirmed else "published_match_squads"),
        "fixture_key": key, "checked_at": checked,
        "note": ("Exact XI retained after first-party announcement verification." if xi_confirmed else "Fixture-specific published squad lists; not the official playing XI.")
    }
    data["published_squads"] = {
        "source": source_url, "status": "published_match_squads", "fixture_key": key,
        "checked_at": checked, "teams": squad_lists
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if xi_confirmed:
        print("Retained confirmed official XI for " + " v ".join(expected) + "; squad extras removed.")
    else:
        print("Stored published squads for " + " v ".join(expected) + ". Official XI remains unconfirmed.")


if __name__ == "__main__":
    main()
