#!/usr/bin/env python3
"""Validate a saved official XI against first-party source provenance; performs no API calls."""
import json, os, re, sys
from pathlib import Path
DATA=Path(__file__).resolve().parents[1]/"data"/"research.json"
ALLOWED=("cricbuzz.com","espncricinfo.com","ilt20.ae","gulfgiants.com","dubaicapitals.com")

def norm(value):
    return re.sub(r"[^a-z0-9]+","",str(value or "").casefold())

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    match=data.get("target_match") or {}
    key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
    xi=data.get("official_playing_xi") or {}
    teams=xi.get("teams") or {}
    source=str(xi.get("source") or "")
    source_ok=any(host in source.casefold() for host in ALLOWED)
    expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
    arrays_ok=all(len(teams.get(team,[]))==11 and len({norm(x) for x in teams.get(team,[])})==11 for team in expected)
    confirmed=(str(xi.get("status","")).casefold()=="confirmed" and xi.get("target_match_key")==key
               and source_ok and arrays_ok and bool(xi.get("announced_at")))
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as out:
        out.write("confirmed="+("true" if confirmed else "false")+"\n")
    if confirmed:
        print("Verified saved official XI: 11 distinct players per team; first-party source provenance confirmed.")
    else:
        print("No verifiable first-party official XI is stored for this fixture; report delivery remains blocked.")
        if not source_ok: print("XI source must be Cricbuzz, ESPNcricinfo, ILT20, or an official team source.")
        if not arrays_ok: print("Both teams must have exactly 11 distinct players.")
if __name__=="__main__":
    main()
