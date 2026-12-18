#!/usr/bin/env python3
"""Fetch sourced player match logs; fall back to profile recent form when logs are unavailable."""
import json, os, re, sys, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://api.api.sh/cricbuzz/v1/"

class ApiFailure(Exception):
    def __init__(self, code, message):
        self.code=code
        super().__init__(f"HTTP {code}: {message}")

def api_get(endpoint, params):
    key=os.getenv("APISH_API_KEY","").strip()
    if not key:
        raise RuntimeError("APISH_API_KEY is not configured; Cricsheet is the primary source and this API is optional.")
    req=urllib.request.Request(BASE+endpoint+"?"+urllib.parse.urlencode(params),
        headers={"x-api-key":key,"Accept":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=90) as res:
            payload=json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body=exc.read().decode("utf-8","replace")[:500]
        raise ApiFailure(exc.code,body) from exc
    if payload.get("success") is False:
        raise RuntimeError(str(payload.get("error","API returned success=false")))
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

def blank_record(item, dt, mid):
    return {"date":dt.isoformat(),"opponent":item.get("opponent") or "",
        "competition":item.get("series_name") or item.get("series") or "",
        "venue":item.get("venue") or "","format":item.get("format") or "",
        "source":item.get("url") or "https://www.cricbuzz.com",
        "match_id":mid,"batting":{},"bowling":{}}

def add_batting(rec,item):
    runs,balls=score_parts(item.get("score"))
    rec["batting"]={"runs":runs,"balls":balls,"fours":item.get("fours"),
        "sixes":item.get("sixes"),"dismissal":item.get("dismissal"),
        "score":item.get("score")}

def add_bowling(rec,item):
    rec["bowling"]={k:item.get(k) for k in ("overs","maidens","runs","wickets","economy")}
    rec["bowling"]["figures"]=item.get("figures") or item.get("score")

def main():
    if not os.getenv("APISH_API_KEY","").strip():
        print("API.SH secondary source skipped: no API key configured. Cricsheet remains the primary player-history source.")
        return 0
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target=parse_date(data.get("target_match",{}).get("date"))
    if not target: raise SystemExit("Target match date is invalid.")
    if (data.get("official_playing_xi") or {}).get("status")!="confirmed":
        raise SystemExit("Cannot fetch histories before both official XIs are confirmed.")

    total=0
    incomplete=[]
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]):
            existing_records=player.get("recent_matches") or []
            if len(existing_records) >= 10:
                total += 10
                continue
            last_check=player.get("history_last_checked_at")
            if last_check:
                try:
                    checked=datetime.fromisoformat(last_check.replace("Z","+00:00"))
                    if checked.tzinfo is None:
                        checked=checked.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc)-checked < timedelta(hours=6):
                        total += len(existing_records)
                        incomplete.append(f'{player.get("name","unknown")} ({len(existing_records)}/10; retry cooldown)')
                        continue
                except ValueError:
                    pass
            player["history_last_checked_at"]=datetime.now(timezone.utc).isoformat()
            pid=player.get("player_id")
            if not pid:
                incomplete.append(f'{player.get("name","unknown")}: no Cricbuzz player ID')
                continue
            merged={}
            # The player-matches endpoint currently documents International, IPL and WPL only.
            # An empty/404 result is normal for some franchise-league players; use profile form
            # as a secondary source, without pretending it supplies ten records.
            for kind in ("batting","bowling"):
                try:
                    payload=api_get("player-matches",{"player_id":pid,"type":kind,"sort":"date","order":"desc"})
                    for item in payload.get("items",[]) or []:
                        dt=parse_date(item.get("date"))
                        mid=str(item.get("match_id") or "")
                        if not dt or dt>=target or not mid: continue
                        rec=merged.setdefault(mid,blank_record(item,dt,mid))
                        if kind=="batting": add_batting(rec,item)
                        else: add_bowling(rec,item)
                except ApiFailure as exc:
                    if exc.code != 404:
                        print(f'Player log unavailable for {player.get("name")} ({kind}): {exc}',file=sys.stderr)
                except Exception as exc:
                    print(f'Player log unavailable for {player.get("name")} ({kind}): {exc}',file=sys.stderr)

            try:
                profile=api_get("player",{"player_id":pid})
                for kind,key in (("batting","recent_batting"),("bowling","recent_bowling")):
                    for item in profile.get(key,[]) or []:
                        dt=parse_date(item.get("date"))
                        mid=str(item.get("match_id") or "")
                        if not dt or dt>=target or not mid: continue
                        rec=merged.setdefault(mid,blank_record(item,dt,mid))
                        if kind=="batting": add_batting(rec,item)
                        else: add_bowling(rec,item)
            except Exception as exc:
                print(f'Profile fallback unavailable for {player.get("name")}: {exc}',file=sys.stderr)

            records=sorted(merged.values(),key=lambda x:x["date"],reverse=True)[:10]
            player["recent_matches"]=records
            total+=len(records)
            if len(records)<10:
                incomplete.append(f'{player.get("name","unknown")} ({len(records)}/10 sourced records)')
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Saved sourced player-match records: {total} across the confirmed XI.")
    if incomplete:
        print("Some player histories remain incomplete; the workbook readiness guard will withhold the full report:")
        for item in incomplete: print(" - "+item)
    else:
        print("All 22 players have ten sourced pre-match records.")

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Player history retrieval failed safely: "+str(exc),file=sys.stderr)
        raise
