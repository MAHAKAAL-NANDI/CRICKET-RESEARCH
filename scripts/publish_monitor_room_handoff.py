#!/usr/bin/env python3
"""Create the explicit GOOGLE IT -> MONITOR ROOM complete-report handoff."""
from __future__ import annotations
import argparse, json, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "setup2-monitor-room"))
from scripts.fixture_time import parse_fixture_kickoff
from scripts.validate_research_ready import validate_ground_stats, validate_player_history_coverage, validate_player_display_fields, fixture_gender
from scripts.validate_squad_preview import validate_player_history
from scripts.xi_validation import validate_official_xi
from monitor_room import safe_key, match_key, validate_report, write_json


def build_handoff(research, fixture, stage):
    if stage not in {"squad_preview", "final_xi"}:
        raise ValueError("Only a validated complete report stage may be handed to MONITOR ROOM.")
    match = dict(research.get("target_match") or {})
    fixture_match = fixture.get("target_match") or {}
    teams = research.get("teams") or []
    expected = (str(match.get("team_1") or ""), str(match.get("team_2") or ""))
    if len(teams) != 2 or tuple(str(t.get("name") or "") for t in teams) != expected:
        raise ValueError("Research teams do not match the target fixture.")
    if any(str(fixture_match.get(k) or "") != str(match.get(k) or "") for k in ("team_1","team_2","date","venue")):
        raise ValueError("GOOGLE IT research and published-squad fixture identities differ.")
    squads = fixture.get("squads") or {}
    published = {}
    for team in expected:
        names = [str(x).strip() for x in squads.get(team, []) if str(x).strip()]
        if len(names) < 11 or len({x.casefold() for x in names}) != len(names):
            raise ValueError("Published squad is missing or has duplicate names for " + team)
        published[team] = names

    h2h = list(research.get("h2h_last_5") or [])
    venue = list(research.get("venue_last_10_matches") or [])
    forms = research.get("team_last_5") or {}
    form_rows = []
    for team in expected:
        form_rows.extend(dict(row, team=team) for row in (forms.get(team) or []))
    same = research.get("same_ground_last_5") or {}
    same_rows = list(same.get("matches") or [])
    for team in expected:
        same_rows.extend(dict(row, team=team) for row in ((same.get("by_team") or {}).get(team) or []))
    ground = research.get("ground_stats") or {}
    ground_ok, reason = validate_ground_stats(venue[:10], ground)
    if not ground_ok:
        raise ValueError("Ground metrics are not verified: " + reason)
    xi_teams = {}
    if stage == "final_xi":
        xi_ok, xi_reason = validate_official_xi(research)
        if not xi_ok:
            raise ValueError("Official XI is not independently valid for handoff: " + xi_reason)
        xi_teams = (research.get("official_playing_xi") or {}).get("teams") or {}
        for team in expected:
            xi_names = [str(name).strip() for name in (xi_teams.get(team) or [])]
            if len(xi_names) != 11 or len({name.casefold() for name in xi_names}) != 11:
                raise ValueError("Final-XI handoff lacks exactly 11 verified names for " + team)
            if not {name.casefold() for name in xi_names}.issubset({name.casefold() for name in published[team]}):
                raise ValueError("Final-XI handoff contains a player outside the published squad for " + team)
    player_records = {}
    target_date = str(match.get("date") or "")
    target_format = str(match.get("format") or "T20").upper()
    target_gender = fixture_gender(match)
    for team in expected:
        player_records[team] = []
        research_team = next(t for t in teams if str(t.get("name") or "") == team)
        by_name = {str(p.get("name") or "").strip().casefold(): p for p in research_team.get("players") or []}
        required_names = published[team] if stage == "squad_preview" else list(xi_teams[team])
        for name in required_names:
            person = by_name.get(name.casefold())
            if person is None:
                # The final-XI report may already have narrowed research players.
                # The handoff still carries the full published squad names, but
                # never fabricates missing histories for non-XI players.
                if stage != "final_xi":
                    raise ValueError("Published-squad history missing for " + name)
                continue
            # Re-run the same strict per-player validator at the handoff boundary.
            # Do not rely only on an earlier workflow step or on the presence of a name.
            try:
                validate_player_history(person, target_date, target_format, target_gender)
            except SystemExit as exc:
                raise ValueError(f"Player history is not complete for {team}/{name}: {exc}") from exc
            coverage_ok, coverage_reason = validate_player_history_coverage(person)
            if not coverage_ok:
                raise ValueError(f"Player history coverage is not verified for {team}/{name}: {coverage_reason}")
            player_records[team].append({
                "name": name, "history_status": person.get("history_status"),
                "history_required_records": person.get("history_required_records", 10),
                "history_verified_records": person.get("history_verified_records", len(person.get("recent_matches") or [])),
                "history_checked_at": person.get("history_checked_at"),
                "history_sources_checked": person.get("history_sources_checked") or [],
                "history_no_appearances_evidence": person.get("history_no_appearances_evidence"),
                "history_career_coverage": person.get("history_career_coverage"),
                "recent_matches": person.get("recent_matches") or [],
            })
        if stage == "squad_preview" and len(player_records[team]) != len(published[team]):
            raise ValueError("Full published-squad player histories are not present for " + team)

    kickoff = parse_fixture_kickoff(match).astimezone(timezone.utc).isoformat()
    official_sources = []
    source_list = match.get("sources") or []
    if isinstance(source_list, str):
        source_list = [source_list]
    fixture_source_list = fixture.get("squad_sources") or {}
    if isinstance(fixture_source_list, dict):
        source_list.extend(fixture_source_list.values())
    for source_obj in (research.get("squad_source"), fixture.get("squad_source")):
        if isinstance(source_obj, dict) and source_obj.get("source"):
            source_list.append(source_obj["source"])
    source_list.extend(match.get("ilt20_roster_urls") or [])
    for candidate in [match.get("icc_match_url"), match.get("bcci_match_url"), *source_list]:
        if candidate and str(candidate).startswith("https://"):
            official_sources.append(str(candidate))
    match_out = {
        "team_1": expected[0], "team_2": expected[1], "date": match.get("date"),
        "scheduled_start_utc": kickoff, "venue": match.get("venue"),
        "cricbuzz_match_id": match.get("cricbuzz_match_id"),
        "icc_match_url": match.get("icc_match_url"), "bcci_match_url": match.get("bcci_match_url"),
        "official_sources": list(dict.fromkeys(official_sources)),
    }
    sections = {
        "head_to_head": {"complete": len(h2h) >= 5, "verified_records": h2h},
        "team_form": {"complete": all(len(forms.get(team) or []) >= 5 for team in expected), "verified_records": form_rows},
        "venue_last_10": {"complete": len(venue) >= 10, "verified_records": venue[:10]},
        "same_ground_last_5": {"complete": same.get("verified") is True and same.get("coverage_complete") is True, "verified_records": same_rows},
        "ground_stats": {"complete": ground_ok, "verified_records": [ground]},
        "team_1_players": {"complete": bool(player_records[expected[0]]), "verified_records": player_records[expected[0]]},
        "team_2_players": {"complete": bool(player_records[expected[1]]), "verified_records": player_records[expected[1]]},
    }
    handoff = {
        "schema_version": "1.0", "report_status": "complete",
        "report_stage": stage, "match": match_out,
        "sections": sections, "published_squads": published,
    }
    if stage == "final_xi":
        xi = research.get("official_playing_xi") or {}
        handoff["official_playing_xi"] = {
            "source": xi.get("source"),
            "source_type": "official" if xi.get("announced_at") else xi.get("source_type"),
            "announced_at": xi.get("announced_at"),
            "observed_at": xi.get("observed_at") or xi.get("verified_at") or datetime.now(timezone.utc).isoformat(),
            "verification_method": xi.get("verification_method"),
            "teams": xi.get("teams") or {},
        }
    validate_report(handoff)
    return handoff


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", required=True, choices=("squad_preview", "final_xi"))
    args = parser.parse_args()
    research = json.loads((ROOT / "data/research.json").read_text(encoding="utf-8"))
    fixture = json.loads((ROOT / "data/fixture.json").read_text(encoding="utf-8"))
    handoff = build_handoff(research, fixture, args.stage)
    key = match_key(handoff["match"])
    destination = ROOT / "setup2-monitor-room/inbox" / (safe_key(key) + ".json")
    write_json(destination, handoff)
    print(json.dumps({"status":"complete","stage":args.stage,"match_key":key,"handoff_path":str(destination)}))


if __name__ == "__main__":
    main()
