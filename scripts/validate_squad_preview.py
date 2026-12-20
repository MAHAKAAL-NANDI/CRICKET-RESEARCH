#!/usr/bin/env python3
"""Validate a clearly labelled squad/roster preview; never treat it as official XI."""
import json
from pathlib import Path
from urllib.parse import urlparse

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"

def valid_https(url):
    parsed = urlparse(str(url or ""))
    return parsed.scheme == "https" and bool(parsed.netloc)

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    key = "|".join(expected + [str(match.get("date") or "")])
    squad = data.get("squad_source") or {}
    status = str(squad.get("status") or "")
    source = str(squad.get("source") or "")
    # Fixture-specific published match squads are preferred. Official team roster pages
    # are acceptable for the PREVIEW stage only, and must be explicitly described as
    # season rosters—not match squads or XI—and bound to this exact fixture key.
    match_squad = status == "published_match_squads"
    roster_preview = (
        status == "published_squad"
        and squad.get("fixture_key") == key
        and "roster" in str(squad.get("note") or "").casefold()
        and "not" in str(squad.get("note") or "").casefold()
        and len(match.get("ilt20_roster_urls") or []) == 2
        and all(valid_https(u) and urlparse(u).netloc.casefold().endswith("ilt20.ae")
                for u in (match.get("ilt20_roster_urls") or []))
    )
    if squad.get("fixture_key") != key or not valid_https(source) or not (match_squad or roster_preview):
        raise SystemExit("Squad preview blocked: no fixture-bound published squad or verified official roster sources.")
    teams = data.get("teams") or []
    if len(teams) != 2 or [str(t.get("name") or "") for t in teams] != expected:
        raise SystemExit("Squad preview blocked: team records do not match the target fixture.")
    for team in teams:
        players = [str(p.get("name") or "").strip() for p in team.get("players", [])]
        players = [p for p in players if p]
        if not 11 <= len(players) <= 30 or len({p.casefold() for p in players}) != len(players):
            raise SystemExit(f"Squad preview blocked: {team.get('name')} must have 11–30 distinct roster names; found {len(players)}.")
    xi = data.get("official_playing_xi") or {}
    if str(xi.get("status") or "").casefold() == "confirmed":
        print("Official XI is marked confirmed; final XI readiness still requires independent exact-fixture validation.")
    else:
        print("Squad preview ready: source-verified published squads/official team rosters validated. NOT the official playing XI.")
if __name__ == "__main__":
    main()
