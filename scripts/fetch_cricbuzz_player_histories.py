#!/usr/bin/env python3
"""Fill missing recent T20 player logs from API.SH's Cricbuzz player endpoints.

Cricsheet remains the primary ball-by-ball source. This adapter fills archive
coverage gaps using Cricbuzz's match-by-match batting/bowling logs and profile
career totals. It never fabricates a score or a bowling figure.
"""
import json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://api.api.sh/cricbuzz/v1"

def get(path, params):
    key=os.getenv("APISH_API_KEY","").strip()
    if not key:
        raise RuntimeError("APISH_API_KEY is not configured.")
    query=urllib.parse.urlencode(params)
    req=urllib.request.Request(BASE+path+"?"+query, headers={"x-api-key":key,"Accept":"application/json","User-Agent":"NandiCricketResearch/1.0"})
    with urllib.request.urlopen(req,timeout=90) as response:
        payload=json.loads(response.read().decode("utf-8"))
    if payload.get("success") is False:
        raise RuntimeError(str(payload.get("error") or "Cricbuzz API request failed"))
    return payload

def parse_batting(score):
    m=re.search(r"(\d+)\s*\*?\s*\((\d+)\)",str(score or ""))
    return {"runs":int(m.group(1)),"balls":int(m.group(2))} if m else {}

def parse_bowling(score):
    s=str(score or "").strip()
    m=re.search(r"(\d+)\s*[-/]\s*(\d+)",s)
    if not m: return {}
    return {"wickets":int(m.group(1)),"runs":int(m.group(2))}

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target_date=str((data.get("target_match") or {}).get("date") or "")
    changed=0
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]):
            if len(player.get("recent_matches") or [])>=10: continue
            pid=player.get("player_id")
            if not pid:
                print("Skip player without Cricbuzz player_id: "+str(player.get("name")))
                continue
            try:
                profile=get("/player",{"player_id":pid})
                batting_totals=(profile.get("batting") or {}).get("t20") or {}
                bowling_totals=(profile.get("bowling") or {}).get("t20") or {}
                career_matches=max(int(batting_totals.get("matches") or 0),int(bowling_totals.get("matches") or 0))
                if career_matches>0:
                    player["history_required_records"]=min(10,career_matches)
                    player["history_coverage_source"]=profile.get("url") or "https://www.cricbuzz.com/profiles/"+str(pid)
                bat=get("/player-matches",{"player_id":pid,"type":"batting","raw":"0"})
                bowl=get("/player-matches",{"player_id":pid,"type":"bowling","raw":"0"})
                by_id={}
                for discipline,payload in (("batting",bat),("bowling",bowl)):
                    for item in payload.get("items") or []:
                        mid=str(item.get("match_id") or "")
                        date=str(item.get("date") or "")
                        if not mid or not date: continue
                        rec=by_id.setdefault(mid,{
                            "date":date,"opponent":item.get("opponent") or "",
                            "competition":item.get("series_name") or "T20",
                            "venue":item.get("venue") or "","format":item.get("format") or "T20",
                            "source":item.get("url") or profile.get("url") or "",
                            "match_id":mid,"batting":{},"bowling":{}
                        })
                        if not rec.get("opponent") and item.get("opponent"): rec["opponent"]=item["opponent"]
                        if not rec.get("venue") and item.get("venue"): rec["venue"]=item["venue"]
                        value=parse_batting(item.get("score")) if discipline=="batting" else parse_bowling(item.get("score"))
                        if value: rec[discipline]=value
                # Cricbuzz log dates are display dates; sort using parsed date where possible.
                incoming=[]
                for rec in by_id.values():
                    try:
                        rec["_sort"]=datetime.strptime(rec["date"],"%d %b %y")
                    except ValueError:
                        rec["_sort"]=datetime.min
                    if target_date and rec["_sort"].date().isoformat()>=target_date: continue
                    rec["date"]=rec["_sort"].date().isoformat() if rec["_sort"]!=datetime.min else rec["date"]
                    rec.pop("_sort",None)
                    if rec.get("source") and rec.get("opponent"): incoming.append(rec)
                merged={str(r.get("match_id") or r.get("date")):r for r in (player.get("recent_matches") or [])}
                for rec in incoming:
                    merged.setdefault(str(rec.get("match_id") or rec.get("date")),rec)
                records=sorted(merged.values(),key=lambda r:str(r.get("date") or ""),reverse=True)[:10]
                player["recent_matches"]=records
                player["history_source"]="Cricsheet + Cricbuzz player match logs"
                changed+=1
                print(f'{player.get("name")}: {len(records)}/10 records; documented T20 career matches={career_matches or "unknown"}')
            except Exception as exc:
                print(f'Player history fallback failed for {player.get("name")}: {exc}',file=sys.stderr)
    if changed:
        data["cricbuzz_player_history_checked_at"]=datetime.now().astimezone().isoformat()
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc:
        print("Cricbuzz player history fallback failed safely: "+str(exc),file=sys.stderr)
        sys.exit(1)
