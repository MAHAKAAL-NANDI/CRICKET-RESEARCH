#!/usr/bin/env python3
"""Load the exact fixture's published squads; never hard-code a previous match."""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
FIXTURE = ROOT / "data" / "fixture.json"


def norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def main(apply_verified_xi=False, preserve_published_squads=False):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    target = fixture.get("target_match") or {}
    expected = [str(target.get("team_1") or "").strip(), str(target.get("team_2") or "").strip()]
    date = str(target.get("date") or "").strip()
    key = "|".join(expected + [date])
    source = str(fixture.get("squad_source") or "").strip()
    squad_sources = fixture.get("squad_sources") or {}
    squads = fixture.get("squads") or {}
    if not all(expected) or expected[0] == expected[1] or not date:
        raise SystemExit("Fixture squad loader: data/fixture.json has no valid target fixture.")
    if not source.startswith("https://"):
        raise SystemExit("Fixture squad loader: squad_source must be an HTTPS source.")
    team_sources = {team: str(squad_sources.get(team) or source).strip() for team in expected}
    if any(not value.startswith("https://") for value in team_sources.values()):
        raise SystemExit("Fixture squad loader: each team squad source must be HTTPS.")
    for team in expected:
        names = [str(name).strip() for name in squads.get(team, []) if str(name).strip()]
        if len(names) < 11 or len({norm(name) for name in names}) != len(names):
            raise SystemExit(f"Fixture squad loader: {team} needs at least 11 unique published squad names.")

    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    active_key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    if active_key != key:
        raise SystemExit("Fixture squad loader: loaded research target does not match data/fixture.json.")

    role_config = fixture.get("player_roles") or {}
    role_maps = {}
    role_allowlist = {"Batter", "Bowler", "All-rounder", "Wicketkeeper"}
    role_aliases = {
        "batsman": "Batter", "batter": "Batter", "batters": "Batter",
        "bowler": "Bowler", "bowlers": "Bowler",
        "all rounder": "All-rounder", "all-rounder": "All-rounder", "allrounder": "All-rounder",
        "wicketkeeper": "Wicketkeeper", "wicket keeper": "Wicketkeeper", "keeper": "Wicketkeeper",
    }
    for team in expected:
        role_maps[team] = {}
        for role, entries in (role_config.get(team) or {}).items():
            category = role_aliases.get(" ".join(str(role).casefold().replace("_", " ").split()))
            if isinstance(entries, dict):
                entries = [{"name": player_name, **(metadata if isinstance(metadata, dict) else {})}
                           for player_name, metadata in entries.items()]
            for entry in entries if isinstance(entries, list) else []:
                metadata = entry if isinstance(entry, dict) else {}
                player_name = str(metadata.get("name") or entry or "").strip()
                if not player_name:
                    continue
                role_category = str(metadata.get("role_category") or category or "").strip()
                role_source_url = str(metadata.get("role_source_url") or "").strip()
                role_source_name = str(metadata.get("role_source_name") or "").strip()
                role_verified_at = str(metadata.get("role_verified_at") or "").strip()
                source_ok = (role_category in role_allowlist
                             and role_source_url.startswith("https://")
                             and bool(role_source_name) and bool(role_verified_at))
                role_maps[team][norm(player_name)] = {
                    "role": role_category if role_category in role_allowlist else "Unverified",
                    "role_category": role_category if role_category in role_allowlist else None,
                    "role_source_url": role_source_url or None,
                    "role_source_name": role_source_name or None,
                    "role_verified_at": role_verified_at or None,
                    "verified": bool(source_ok),
                }

    xi = data.get("official_playing_xi") or {}
    try:
        try:
            from xi_validation import validate_official_xi
        except ModuleNotFoundError:
            from scripts.xi_validation import validate_official_xi
        xi_confirmed = validate_official_xi(data)[0]
    except Exception:
        xi_confirmed = False
    xi_teams = xi.get("teams") or {}
    if apply_verified_xi and not xi_confirmed:
        raise SystemExit("Fixture squad loader: --apply-verified-xi requires verified exact-fixture official XIs.")
    if apply_verified_xi and preserve_published_squads:
        raise SystemExit("Fixture squad loader: choose either --apply-verified-xi or --preserve-published-squads.")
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
        # Setup 2 always collects every published-squad member first. The
        # final-XI list is applied only in the explicit post-collection pass.
        filter_to_xi = apply_verified_xi or (xi_confirmed and not preserve_published_squads)
        selected = (
            [str(name).strip() for name in (xi_teams.get(team) or [])]
            if filter_to_xi else
            [str(name).strip() for name in squads[team] if str(name).strip()]
        )
        if filter_to_xi and (len(selected) != 11 or len({norm(name) for name in selected}) != 11):
            raise SystemExit(f"Fixture squad loader: confirmed XI for {team} is malformed.")
        old_players = {
            norm(player.get("name")): player
            for player in (prior_teams.get(team) or {}).get("players", [])
            if player.get("name")
        }
        players = []
        for name in selected:
            old = dict(old_players.get(norm(name)) or {})
            old["name"] = name
            role_info = role_maps[team].get(norm(name), {
                "role": "Unverified", "role_category": None, "role_source_url": None,
                "role_source_name": None, "role_verified_at": None, "verified": False,
            })
            old["role"] = role_info["role"]
            old["role_category"] = role_info.get("role_category")
            old["role_source_url"] = role_info.get("role_source_url")
            old["role_source_name"] = role_info.get("role_source_name")
            old["role_verified_at"] = role_info.get("role_verified_at")
            old["role_verified"] = role_info["verified"]
            old.setdefault("batting", {})
            old.setdefault("bowling", {})
            old.setdefault("recent_matches", [])
            old.setdefault("history_required_records", 10)
            if filter_to_xi and old.get("history_status") == "pending_official_xi":
                # Preserve prefetch rows for the confirmed XI; squad extras are
                # removed because selected now contains only the official 11.
                # Strict history marking and source collectors revalidate coverage.
                for field in ("history_status", "history_checked_at", "history_sources_checked",
                              "history_verified_records", "history_deferred_record_count"):
                    old.pop(field, None)
            # Keep all history fields intact while the full published squads
            # are being researched. Filtering must never happen before this pass.
            players.append(old)
        output.append({"name": team, "players": players, "squad_source": team_sources[team], "squad_checked_at": checked})

    data["teams"] = output
    data["squad_source"] = {
        "source": source, "sources": team_sources,
        "status": "official_playing_xi" if filter_to_xi else "published_match_squads",
        "fixture_key": key,
        "checked_at": checked,
        "note": ("Verified official XI applied after full-squad history collection; non-playing squad members removed."
                 if apply_verified_xi else "Verified official XI retained; squad extras removed."
                 if filter_to_xi else
                 "Full published squads retained for independent player-history collection; official XI filtering is deferred." if preserve_published_squads else
                 "Published squads for this fixture; not the official playing XI.")
    }
    data["published_squads"] = {
        "source": source, "sources": team_sources, "status": "published_match_squads",
        "fixture_key": key, "checked_at": checked,
        "teams": {team: [str(n).strip() for n in squads[team] if str(n).strip()] for team in expected}
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    counts = [len(team["players"]) for team in output]
    stage = ("verified official XI after full-squad collection" if apply_verified_xi else
             "verified official XI" if filter_to_xi else "full published squads")
    print(f"Loaded {stage}: {expected[0]} {counts[0]}, {expected[1]} {counts[1]}; source={source}")


if __name__ == "__main__":
    args = set(sys.argv[1:])
    allowed = {"--apply-verified-xi", "--preserve-published-squads"}
    if args - allowed or len(args) != len(set(args)) or len(args) > 1:
        raise SystemExit("Usage: fetch_match_squads.py [--apply-verified-xi|--preserve-published-squads]")
    main(
        apply_verified_xi="--apply-verified-xi" in args,
        preserve_published_squads="--preserve-published-squads" in args,
    )
