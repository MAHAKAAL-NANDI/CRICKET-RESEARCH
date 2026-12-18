#!/usr/bin/env python3
"""Fill Cricsheet gaps from API.SH Cricbuzz player profiles and match logs.

Cricbuzz profile responses expose recent_batting/recent_bowling directly;
player-matches is used as a secondary source. Unknown or unavailable records
are never invented and failed lookups never mark a player complete.
"""
import json, os, re, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://api.api.sh/cricbuzz/v1"

def get(path, params):
    key=os.getenv("APISH_API_KEY","").strip()
    if not key:
        raise RuntimeError("APISH_API_KEY is not configured.")
    req=urllib.request.Request(BASE+path+"?"+urllib.parse.urlencode(params),
        headers={"x-api-key":key,"Accept":"application/json","User-Agent":"NandiCricketResearch/1.0"})
    try:
        with urllib.request.urlopen(req,timeout=90) as response:
            payload=json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail=err.read().decode("utf-8","replace")[:1200]
        # API.SH returns 404 when a player has no match-log rows in its
        # supported competitions. Profile recent-form rows remain usable.
        if err.code == 404 and path == "/player-matches":
            return {"items":[]}
        raise RuntimeError(f"API.SH {err.code} for {path}: {detail}") from None
    if payload.get("success") is False:
        raise RuntimeError(str(payload.get("error") or "Cricbuzz API request failed"))
    return payload.get("data") if isinstance(payload.get("data"),dict) else payload

def parse_batting(score):
    m=re.search(r"(\d+)\s*\*?\s*\((\d+)\)",str(score or ""))
    return {"runs":int(m.group(1)),"balls":int(m.group(2))} if m else {}

def parse_bowling(score):
    m=re.search(r"(\d+)\s*[-/]\s*(\d+)",str(score or ""))
    return {"wickets":int(m.group(1)),"runs":int(m.group(2))} if m else {}

def parse_date(value):
    for fmt in ("%d %b %y","%Y-%m-%d","%d %b %Y"):
        try: return datetime.strptime(str(value),fmt).date()
        except ValueError: pass
    return None

def record_from_item(item, discipline, profile_url=""):
    fmt=str(item.get("format") or "T20").upper()
    if fmt not in ("T20","T20I","IPL","ILT20","BBL","CPL","PSL","SA20","HUNDRED","WPL"):
        return None
    date=parse_date(item.get("date"))
    mid=str(item.get("match_id") or "")
    if not date or not mid: return None
    value=parse_batting(item.get("score")) if discipline=="batting" else parse_bowling(item.get("figures") or item.get("score"))
    rec={"date":date.isoformat(),"opponent":item.get("opponent") or "",
         "competition":item.get("series_name") or item.get("tournament") or "T20",
         "venue":item.get("venue") or "","format":fmt,
         "source":item.get("url") or profile_url,"match_id":mid,
         "batting":{},"bowling":{}}
    if value: rec[discipline]=value
    return rec

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target=parse_date((data.get("target_match") or {}).get("date"))
    changed=0
    failures=[]
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]):
            existing=player.get("recent_matches") or []
            if len(existing)>=10: continue
            pid=player.get("player_id")
            if not pid: continue
            try:
                # API.SH documents player_id (integer) for /player.
                profile=get("/player",{"player_id":int(pid)})
                profile_url=profile.get("url") or f"https://www.cricbuzz.com/profiles/{pid}"
                bat_stats=(profile.get("batting") or {}).get("t20") or {}
                bowl_stats=(profile.get("bowling") or {}).get("t20") or {}
                # Missing T20 career fields are unknown, not a verified zero.
                # Only lower the 10-record requirement when the profile explicitly
                # publishes a T20 match count (including an explicit zero).
                career_values=[x.get("matches") for x in (bat_stats,bowl_stats) if x.get("matches") is not None]
                if career_values:
                    career=max(int(x) for x in career_values)
                    player["history_required_records"]=min(10,career)
                    print(f'{player.get("name")}: profile confirms {career} T20 career matches.')
                else:
                    print(f'{player.get("name")}: no T20 career count published; keeping 10-record requirement.')
                player["history_coverage_source"]=profile_url
                by_id={}
                for discipline,items_key in (("batting","recent_batting"),("bowling","recent_bowling")):
                    for item in profile.get(items_key) or []:
                        rec=record_from_item(item,discipline,profile_url)
                        if rec and (not target or parse_date(rec["date"])<target):
                            by_id.setdefault(rec["match_id"],{"batting":{},"bowling":{},**rec})
                # API.SH's match-log endpoint covers internationals, IPL and WPL,
                # not domestic franchise leagues such as ILT20/BBL/PSL. Avoid guaranteed
                # empty 404 calls for players whose profile shows none of those formats.
                supported_logs=any(str(item.get("format") or "").upper() in {"T20I","IPL","WPL"}
                    for key in ("recent_batting","recent_bowling") for item in (profile.get(key) or []))
                for discipline in ("batting","bowling"):
                    if not supported_logs: continue
                    try:
                        # Use only documented parameters. The format filter is not "t20";
                        # fetch the available log rows, then filter T20 records locally.
                        logs=get("/player-matches",{"player_id":int(pid),"type":discipline})
                    except urllib.error.HTTPError as err:
                        if err.code==404: continue
                        raise
                    items=logs.get("items") or logs.get("matches") or logs.get("results") or []
                    if not isinstance(items,list):
                        raise RuntimeError(f"Unexpected /player-matches response for {player.get('name')}")
                    for item in items:
                        rec=record_from_item(item,discipline,profile_url)
                        if not rec or (target and parse_date(rec["date"])>=target): continue
                        old=by_id.setdefault(rec["match_id"],rec)
                        if rec.get(discipline): old[discipline]=rec[discipline]
                        for k in ("opponent","venue","source","competition","format"):
                            if not old.get(k) and rec.get(k): old[k]=rec[k]
                merged={str(r.get("match_id") or r.get("date")):r for r in existing}
                for mid,rec in by_id.items(): merged.setdefault(mid,rec)
                records=sorted(merged.values(),key=lambda r:parse_date(r.get("date")) or datetime.min.date(),reverse=True)[:10]
                player["recent_matches"]=records
                player["history_source"]="Cricsheet + Cricbuzz profile recent form + player match logs"
                changed+=1
                print(f'{player.get("name")}: {len(records)} sourced rows; required={player["history_required_records"]}; profile T20 matches={career}')
            except Exception as exc:
                message=f'Player history fallback failed for {player.get("name")}: {exc}'
                failures.append(message)
                print(message,file=sys.stderr)
    if changed:
        data["cricbuzz_player_history_checked_at"]=datetime.now().astimezone().isoformat()
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    if failures:
        raise RuntimeError(f"{len(failures)} player history lookups failed; refusing a green fallback step.")
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc:
        print("Cricbuzz player history fallback failed safely: "+str(exc),file=sys.stderr)
        sys.exit(1)
