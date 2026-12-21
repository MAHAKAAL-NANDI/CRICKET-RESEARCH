#!/usr/bin/env python3
"""Apply the user-selected data/fixture.json to research.json before collection/rendering."""
import json
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/"data"/"fixture.json"
DATA=ROOT/"data"/"research.json"

def main():
    fixture=json.loads(FIXTURE.read_text(encoding="utf-8"))
    target=fixture.get("target_match") or {}
    names=[str(target.get("team_1") or "").strip(),str(target.get("team_2") or "").strip()]
    date=str(target.get("date") or "").strip()
    time=str(target.get("time") or "").strip()
    venue=str(target.get("venue") or "").strip()
    squads=fixture.get("squads") or {}
    source=str(fixture.get("squad_source") or "").strip()
    if not all(names) or names[0]==names[1] or not date or not time or not venue:
        raise SystemExit("Fixture loader: target_match is missing team/date/time/venue fields.")
    if not source.startswith("https://"):
        raise SystemExit("Fixture loader: squad_source must be an HTTPS source URL.")
    key="|".join([names[0],names[1],date])
    team_records=[]
    for name in names:
        roster=[str(x).strip() for x in squads.get(name,[]) if str(x).strip()]
        if len(roster)<11 or len(roster)!=len(set(x.casefold() for x in roster)):
            raise SystemExit(f"Fixture loader: {name} needs at least 11 unique published squad names.")
        team_records.append({"name":name,"players":[
            {"name":player,"role":"Batsmen","batting":{},"bowling":{},"recent_matches":[],"history_required_records":10}
            for player in roster
        ]})
    data=json.loads(DATA.read_text(encoding="utf-8"))
    data["target_match"]={
        "team_1":names[0],"team_2":names[1],"date":date,"time":time,"venue":venue,
        "format":str(target.get("format") or "T20"),
        "competition":str(target.get("competition") or ""),
        "cricbuzz_match_id":str(target.get("cricbuzz_match_id") or ""),
        "sources":[source],
    }
    data["teams"]=team_records
    data["squad_source"]={
        "status":"published_match_squads","fixture_key":key,"source":source,
        "checked_at":datetime.now(timezone.utc).isoformat(),
        "note":"Published match squads for this exact fixture; preview only, not the official playing XI."
    }
    # Clear fixture-specific data from the previous match to prevent cross-fixture contamination.
    for field in ("h2h_last_5","venue_last_10_matches","team_last_5","same_ground_last_5","ground_stats"):
        data[field]=[] if field in ("h2h_last_5","venue_last_10_matches") else ({} if field in ("team_last_5","ground_stats") else {"verified":False,"matches":[]})
    data["official_playing_xi"]={"status":"unconfirmed","target_match_key":key,"source":None,"announced_at":None,"teams":{},"retrieval_provider":"Awaiting independently verified official XI"}
    data["live_state"]={"dismissed_players":[],"last_updated":None,"source":"","match_id":""}
    data["research_refresh"]={"target_match_key":"","refreshed_at":""}
    # Do not carry a Telegram receipt across fixtures; this is fixture-scoped.
    for field in ("image_delivery","image_preview_delivery"):
        prior=data.get(field) or {}
        if prior.get("target_match_key")!=key:
            data.pop(field,None)
    data["selected_fixture"]={"fixture_key":key,"fixture_id":key.replace("|","-"),"source":source,"source_urls":[source],"checked_at":datetime.now(timezone.utc).isoformat()}
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Fixture loaded: {names[0]} vs {names[1]} | {venue} | {date} {time}; {len(team_records[0]['players'])}/{len(team_records[1]['players'])} squad names. XI remains unconfirmed.")

if __name__=="__main__": main()
