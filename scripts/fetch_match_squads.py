#!/usr/bin/env python3
"""Load the exact fixture's published squads; never hard-code a previous match."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
FIXTURE = ROOT / "data" / "fixture.json"


def norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def main():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    target = fixture.get("target_match") or {}
    expected = [str(target.get("team_1") or "").strip(), str(target.get("team_2") or "").strip()]
    date = str(target.get("date") or "").strip()
    key = "|".join(expected + [date])
    data = json.loads(DATA.read_text(encoding="utf-8"))
    verified_google = data.get("google_verified_squads") or {}
    verified_sources = data.get("google_verified_squad_sources") or {}
    google_fixture_key = "|".join([
        str(target.get("team_1") or ""), str(target.get("team_2") or ""),
        str(target.get("date") or ""), str(target.get("venue") or ""),
    ])
    use_google_verified = (
        data.get("google_squad_verification_status") == "complete"
        and all(
            team in verified_google
            and str((verified_sources.get(team) or {}).get("fixture_key") or "") == google_fixture_key
            and (verified_sources.get(team) or {}).get("status") == "verified_published_squad"
            for team in expected
        )
    )
    source = str(fixture.get("squad_source") or "").strip()
    squad_sources = fixture.get("squad_sources") or {}
    squads = verified_google if use_google_verified else (fixture.get("squads") or {})
    if not all(expected) or expected[0] == expected[1] or not date:
        raise SystemExit("Fixture squad loader: data/fixture.json has no valid target fixture.")
    if use_google_verified:
        source = str((verified_sources.get(expected[0]) or {}).get("source_url") or "")
        team_sources = {
            team: str((verified_sources.get(team) or {}).get("source_url") or "").strip()
            for team in expected
        }
    else:
        if not source:
            source = next((str((verified_sources.get(team) or {}).get("source_url") or "") for team in expected
                           if (verified_sources.get(team) or {}).get("source_url")), "")
        team_sources = {
            team: str(squad_sources.get(team) or source or (verified_sources.get(team) or {}).get("source_url") or "").strip()
            for team in expected
        }
    for team in expected:
        names = [str(name).strip() for name in squads.get(team, []) if str(name).strip()]
        if len(names) < 11 or len({norm(name) for name in names}) != len(names):
            raise SystemExit(f"Fixture squad loader: {team} needs at least 11 unique published squad names.")
        if not team_sources[team].startswith("https://"):
            raise SystemExit(f"Fixture squad loader: {team} needs a verified HTTPS published-squad source.")
    match = data.get("target_match") or {}
    active_key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    if active_key != key:
        raise SystemExit("Fixture squad loader: loaded research target does not match data/fixture.json.")

    role_config = fixture.get("player_roles") or {}
    role_maps = {}
    for team in expected:
        role_maps[team] = {}
        for role, players_in_role in (role_config.get(team) or {}).items():
            for player_name in players_in_role:
                role_maps[team][norm(player_name)] = {"role": role, "verified": role != "Unverified"}

    xi = data.get("official_playing_xi") or {}
    try:
        from xi_validation import validate_official_xi
        xi_confirmed = validate_official_xi(data)[0]
    except Exception:
        xi_confirmed = False
    xi_teams = xi.get("teams") or {}
    if xi.get("status") == "confirmed" and not xi_confirmed:
        data["official_playing_xi_candidate"] = {
            **xi, "status": "candidate_unverified",
            "note": "Saved XI failed first-party source, timestamp, fixture, or 11-player validation."
        }
        data["official_playing_xi"] = {
            "status": "unconfirmed", "target_match_key": key,
            "source": None, "announced_at": None, "teams": {},
            "note": "Waiting for valid first-party XI evidence."
        }
        xi_teams = {}

    previous_squad_state = data.get("squad_source") or {}
    same_fixture_history = previous_squad_state.get("fixture_key") == key
    prior_teams = (
        {str(team.get("name") or ""): team for team in data.get("teams", [])}
        if same_fixture_history else {}
    )
    checked = datetime.now(timezone.utc).isoformat()
    output = []
    for team in expected:
        # GOOGLE IT is the men's T20-family first setup: preserve every published
        # squad member even when XI evidence is present. Other formats retain the
        # legacy XI selection behavior used by their independent report workflows.
        target_format = str(target.get("format") or "T20").upper()
        target_gender = str(target.get("gender") or "").casefold()
        labels = " ".join(str(target.get(k) or "") for k in ("team_1", "team_2", "competition")).casefold()
        if not target_gender:
            target_gender = "female" if any(token in labels for token in ("women", "woman", "female")) else "male"
        full_squad_research = target_format in {"T20", "T20I", "IT20"} and target_gender == "male"
        if xi_confirmed and not full_squad_research:
            selected = [str(name).strip() for name in (xi_teams.get(team) or [])]
            if len(selected) != 11 or len({norm(name) for name in selected}) != 11:
                raise SystemExit(f"Fixture squad loader: confirmed XI for {team} is malformed.")
        else:
            selected = [str(name).strip() for name in squads[team] if str(name).strip()]
        old_players = {
            norm(player.get("name")): player
            for player in (prior_teams.get(team) or {}).get("players", [])
            if player.get("name")
        }
        players = []
        for name in selected:
            old = dict(old_players.get(norm(name)) or {})
            old["name"] = name
            role_info = role_maps[team].get(norm(name), {"role": "Unverified", "verified": False})
            old["role"] = role_info["role"]
            old["role_verified"] = role_info["verified"]
            old.setdefault("batting", {})
            old.setdefault("bowling", {})
            old.setdefault("recent_matches", [])
            old.setdefault("history_required_records", 10)
            if xi_confirmed and old.get("history_status") == "pending_official_xi":
                # Preserve prefetch rows for the confirmed XI; squad extras are
                # removed because selected now contains only the official 11.
                # Strict history marking and source collectors revalidate coverage.
                for field in ("history_status", "history_checked_at", "history_sources_checked",
                              "history_verified_records", "history_deferred_record_count"):
                    old.pop(field, None)
            # Pre-XI reports are names-only. Player-history collectors are
            # deferred until the exact official XI is verified.
            if not xi_confirmed:
                old.pop("history_deferred_record_count", None)
            players.append(old)
        output.append({"name": team, "players": players, "squad_source": team_sources[team], "squad_checked_at": checked})

    data["teams"] = output
    data["squad_source"] = {
        "source": source, "sources": team_sources,
        "status": "published_match_squads" if full_squad_research or not xi_confirmed else "official_playing_xi",
        "fixture_key": key,
        "checked_at": checked,
        "note": ("Full published squads retained for men's T20-family research independently of official XI status." if full_squad_research else ("Verified XI selected for this non-GOOGLE-IT format." if xi_confirmed else "Published squads loaded; official XI remains unconfirmed."))
    }
    data["published_squads"] = {
        "source": source, "sources": team_sources, "status": "published_match_squads",
        "fixture_key": key, "checked_at": checked,
        "teams": {team: [str(n).strip() for n in squads[team] if str(n).strip()] for team in expected},
        "verification": {
            team: (verified_sources.get(team) or {}).get("verification", {
                "status": (verified_sources.get(team) or {}).get("status", "fixture_supplied_source"),
                "source_url": (verified_sources.get(team) or {}).get("source_url")
            })
            for team in expected
        }
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    counts = [len(team["players"]) for team in output]
    stage = "verified official XI" if xi_confirmed else "published squads (not XI)"
    print(f"Loaded {stage}: {expected[0]} {counts[0]}, {expected[1]} {counts[1]}; source={source}")


if __name__ == "__main__":
    main()
