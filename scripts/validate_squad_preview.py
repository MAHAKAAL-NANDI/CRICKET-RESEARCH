#!/usr/bin/env python3
"""Validate a clearly labelled full-squad preview; this is not the official-XI gate."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    squad = data.get("squad_source") or {}
    if squad.get("fixture_key") != key or squad.get("status") not in ("published_squad", "published_match_squads") or not str(squad.get("source") or "").startswith("https://"):
        raise SystemExit("Squad preview blocked: published match-squad source is not verified for this fixture.")
    teams = data.get("teams") or []
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    if len(teams) != 2 or [str(t.get("name") or "") for t in teams] != expected:
        raise SystemExit("Squad preview blocked: team records do not match the target fixture.")
    for team in teams:
        players = [str(p.get("name") or "").strip() for p in team.get("players", [])]
        players = [p for p in players if p]
        if not 11 <= len(players) <= 30 or len({p.casefold() for p in players}) != len(players):
            raise SystemExit(f"Squad preview blocked: {team.get('name')} must have 11–30 distinct published squad names; found {len(players)}.")
    xi = data.get("official_playing_xi") or {}
    if str(xi.get("status") or "").casefold() == "confirmed":
        print("Official XI is confirmed; full XI readiness validation remains the final-report gate.")
    else:
        print("Squad preview ready: complete published squad lists validated. This is explicitly NOT the official playing XI.")
if __name__ == "__main__":
    main()
