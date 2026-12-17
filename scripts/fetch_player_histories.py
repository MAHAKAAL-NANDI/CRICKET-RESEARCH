#!/usr/bin/env python3
"""Fetch sourced Cricbuzz batting and bowling match logs for the confirmed XI."""
import json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/"data"/"research.json"
BASE="https://api.api.sh/cricbuzz/v1/player-matches"
def api_get(params):
    key=os.getenv("APISH_API_KEY","").strip()
    if not key: raise SystemExit("APISH_API_KEY secret is missing.")
    req=urllib.request.Request(BASE+"?"+urllib.parse.urlencode(params),headers={"x-api-key":key,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=90) as res: payload=json.loads(res.read().decode("utf-8"))
    if payload.get("success") is False: raise RuntimeError("API.SH player-matches failed: "+str(payload.get("error","unknown error")))
    return payload
def parse_date(s):
    s=str(s or "").strip()
    for fmt in ("%d %b %y","%d %b %Y","%Y-%m-%d","%d %B %Y"):
        try: return datetime.strptime(s,fmt).date()
        except ValueError: pass
    return None
def score_parts(value):
    m=re.search(r"(\d+)\s*\(\s*(\d+)\s*\)",str(value or ""))
    return (int(m.group(1)),int(m.group(2))) if m else (None,None)
def bowling_parts(item):
    # Preserve explicit provider fields only; do not infer overs/maidens/economy.
    return {k:item.get(src) for k,src in (("overs","overs"),("maidens","maidens"),("runs","runs"),("wickets","wickets"),("economy","economy"))}
def main():
    data=json.loads(DATA.read_text(encoding="utf-8")); target=parse_date(data.get("target_match",{}).get("date"))
    if not target: raise SystemExit("Target match date is invalid.")
    xi=data.get("official_playing_xi") or {}
    if xi.get("status")!="confirmed": raise SystemExit("Cannot fetch player histories before both official XIs are confirmed.")
    total=0; short=[]
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]):
            pid=player.get("player_id")
            if not pid: short.append(player.get("name","unknown")+" (no player id)"); continue
            merged={}
            for kind in ("batting","bowling"):
                payload=api_get({"player_id":pid,"type":kind,"sort":"date","order":"desc"})
                for item in payload.get("items",[]) or []:
                    dt=parse_date(item.get("date"))
                    if not dt or dt>=target: continue
                    mid=str(item.get("match_id") or "")
                    if not mid: continue
                    rec=merged.setdefault(mid,{"date":dt.isoformat(),"opponent":item.get("opponent") or "","competition":item.get("series_name") or item.get("series") or "","venue":item.get("venue") or "","source":item.get("url") or "https://www.cricbuzz.com","match_id":mid,"batting":{},"bowling":{}})
                    if kind=="batting":
                        runs,balls=score_parts(item.get("score"))
                        rec["batting"]={"runs":runs,"balls":balls,"fours":item.get("fours"),"sixes":item.get("sixes"),"dismissal":item.get("dismissal")}
                    else:
                        rec["bowling"]=bowling_parts(item)
                        rec["bowling"]["figures"]=item.get("figures") or item.get("score")
            records=sorted(merged.values(),key=lambda x:x["date"],reverse=True)[:10]
            player["recent_matches"]=records
            total+=len(records)
            if len(records)<10: short.append(f'{player.get("name","unknown")} ({len(records)}/10)')
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Saved sourced match logs: {total} player-match records.")
    if short:
        print("History incomplete (report remains blocked): "+"; ".join(short))
    else: print("All 22 players have ten sourced pre-match records.")
if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Player history retrieval failed safely: "+str(exc),file=sys.stderr); raise
