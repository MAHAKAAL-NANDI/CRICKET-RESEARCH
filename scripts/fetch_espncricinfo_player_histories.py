#!/usr/bin/env python3
"""Use ESPNcricinfo Statsguru as the independent all-T20 player-history fallback."""
import json, os, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://api.api.sh"

def norm(value):
    return re.sub(r"[^a-z0-9]+"," ",str(value or "").casefold()).strip()

def api_get(path,params):
    key=os.getenv("APISH_API_KEY","").strip()
    if not key: raise RuntimeError("APISH_API_KEY is missing.")
    url=BASE+path+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={"x-api-key":key,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=90) as response:
        payload=json.loads(response.read().decode("utf-8"))
    if payload.get("success") is False:
        raise RuntimeError(str(payload.get("error") or path+" failed"))
    return payload.get("data") if isinstance(payload.get("data"),dict) else payload

def exact_player_id(name):
    result=api_get("/espn/v1/search",{"q":name,"limit":10})
    players=(result.get("results") or {}).get("player") or []
    exact=[p for p in players if norm(p.get("name"))==norm(name)
           and ("espncricinfo.com" in str(p.get("url") or "").casefold()
                or "cricket" in str(p.get("sport") or "").casefold()
                or "cricket" in str(p.get("league") or "").casefold())]
    if len(exact)!=1:
        raise RuntimeError(f"ESPN search did not return one unambiguous Cricinfo player for {name}.")
    item=exact[0]
    match=re.search(r"(?:cricketers|player)/[^/]*?(\d+)(?:/|$)",str(item.get("url") or ""))
    pid=match.group(1) if match else str(item.get("id") or "")
    if not pid.isdigit(): raise RuntimeError(f"No numeric ESPNcricinfo player ID for {name}.")
    return pid,str(item.get("url") or "")

def table_rows(payload):
    tables=payload.get("tables") if isinstance(payload,dict) else None
    if isinstance(tables,dict): tables=list(tables.values())
    if not isinstance(tables,list): return []
    output=[]
    for table in tables:
        if not isinstance(table,dict): continue
        columns=table.get("columns") or []
        keys=[]
        for col in columns:
            if isinstance(col,dict): keys.append(str(col.get("key") or col.get("label") or "").casefold().replace(" ","_"))
            else: keys.append(str(col).casefold().replace(" ","_"))
        for row in table.get("rows") or []:
            if isinstance(row,dict):
                output.append({str(k).casefold().replace(" ","_"):v for k,v in row.items()})
            elif isinstance(row,(list,tuple)) and keys:
                output.append({key:value for key,value in zip(keys,row) if key})
    return output

def find_match_count(payload):
    # Statsguru returns summary tables; read the explicit Mat/Matches cell.
    for row in table_rows(payload):
        for key in ("matches","matches_played","mat","m"):
            value=row.get(key)
            if isinstance(value,int): return value
            if isinstance(value,str) and value.strip().isdigit(): return int(value.strip())
    if isinstance(payload,dict):
        for key in ("matches","matches_played","mat","m"):
            value=payload.get(key)
            if isinstance(value,int): return value
            if isinstance(value,str) and value.strip().isdigit(): return int(value.strip())
        for key in ("summary","career","stats","batting","overall"):
            value=payload.get(key)
            found=find_match_count(value)
            if found is not None: return found
        for value in payload.values():
            if isinstance(value,(dict,list)):
                found=find_match_count(value)
                if found is not None: return found
    elif isinstance(payload,list):
        for value in payload:
            found=find_match_count(value)
            if found is not None: return found
    return None

def row_candidates(payload):
    found=[]
    def accept(obj):
        date=obj.get("date") or obj.get("start_date") or obj.get("match_date")
        keys={str(k).casefold() for k in obj}
        if date and keys.intersection({"runs","wickets","score","overs","balls","balls_faced","opposition","opponent"}):
            found.append({str(k).casefold().replace(" ","_"):v for k,v in obj.items()})
    for row in table_rows(payload):
        accept(row)
    def walk(obj):
        if isinstance(obj,dict):
            accept(obj)
            for value in obj.values():
                if isinstance(value,(dict,list)): walk(value)
        elif isinstance(obj,list):
            for value in obj:
                if isinstance(value,(dict,list)): walk(value)
    walk(payload)
    unique={}
    for row in found:
        key=str(row.get("match_id") or row.get("date"))+"|"+str(row.get("opposition") or row.get("opponent") or "")
        unique[key]=row
    return list(unique.values())

def first(row,*keys):
    for key in keys:
        if row.get(key) is not None and row.get(key)!="": return row.get(key)
    return None

def convert_rows(batting_payload,bowling_payload,player,profile_url):
    combined={}
    for row in row_candidates(batting_payload):
        date=first(row,"date","start_date","match_date")
        opponent=first(row,"opposition","opponent","opposition_name")
        if not date or not opponent: continue
        match_id=str(first(row,"match_id","id","match") or "")
        key=match_id or "|".join(map(str,(date,opponent,first(row,"ground","venue"))))
        rec=combined.setdefault(key,{"date":str(date),"opponent":str(opponent),
            "competition":str(first(row,"series","competition","tournament") or "T20"),
            "venue":str(first(row,"ground","venue") or ""),
            "format":"T20","source":str(first(row,"url","match_url") or profile_url),
            "match_id":match_id,"batting":{},"bowling":{}})
        rec["batting"]={"runs":first(row,"runs","r"),"balls":first(row,"balls","balls_faced","bf"),
            "fours":first(row,"fours","4s"),"sixes":first(row,"sixes","6s"),
            "dismissal":first(row,"dismissal","how_out") or ""}
    for row in row_candidates(bowling_payload):
        date=first(row,"date","start_date","match_date")
        opponent=first(row,"opposition","opponent","opposition_name")
        if not date or not opponent: continue
        match_id=str(first(row,"match_id","id","match") or "")
        key=match_id or "|".join(map(str,(date,opponent,first(row,"ground","venue"))))
        rec=combined.setdefault(key,{"date":str(date),"opponent":str(opponent),
            "competition":str(first(row,"series","competition","tournament") or "T20"),
            "venue":str(first(row,"ground","venue") or ""),
            "format":"T20","source":str(first(row,"url","match_url") or profile_url),
            "match_id":match_id,"batting":{},"bowling":{}})
        rec["bowling"]={"overs":first(row,"overs","overs_bowled"),
            "maidens":first(row,"maidens","maidens_bowled"),"runs":first(row,"conceded","runs_conceded","runs"),
            "wickets":first(row,"wickets","wkts"),"economy":first(row,"economy","econ")}
    return list(combined.values())

def refresh_player(player):
    name=player.get("name") or ""
    pid,profile_url=exact_player_id(name)
    summary=api_get("/espncricinfo/v1/player/stats",{"id":pid,"format":"t20","type":"batting","view":"summary"})
    career=find_match_count(summary)
    batting=api_get("/espncricinfo/v1/player/stats",{"id":pid,"format":"t20","type":"batting","view":"innings"})
    bowling=api_get("/espncricinfo/v1/player/stats",{"id":pid,"format":"t20","type":"bowling","view":"innings"})
    rows=convert_rows(batting,bowling,player,profile_url)
    def sample_keys(obj):
        if isinstance(obj,dict):
            for value in obj.values():
                if isinstance(value,list) and value and isinstance(value[0],dict):
                    return list(value[0].keys())[:20]
            return list(obj.keys())[:20]
        if isinstance(obj,list) and obj and isinstance(obj[0],dict): return list(obj[0].keys())[:20]
        return []
    print(f"ESPNcricinfo debug {name}: id={pid}; profile={profile_url}; summary_keys={list(summary.keys())[:20]}; batting_keys={sample_keys(batting)}; bowling_keys={sample_keys(bowling)}; parsed_rows={len(rows)}.")
    return name,career,rows,profile_url

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    players=[p for team in data.get("teams",[])[:2] for p in team.get("players",[])
             if len(p.get("recent_matches") or [])<10]
    if not players:
        print("All player histories already have ten sourced rows; ESPNcricinfo fallback skipped.")
        return
    results={}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(refresh_player,p):p for p in players}
        for future in as_completed(futures):
            player=futures[future]
            try:
                name,career,rows,url=future.result()
                results[id(player)]=(career,rows,url)
                print(f"ESPNcricinfo Statsguru: {name}; career T20 matches={career}; match rows={len(rows)}.")
            except Exception as exc:
                print(f"ESPNcricinfo fallback unavailable for {player.get('name')}: {exc}",file=sys.stderr)
    added=0
    for player in players:
        item=results.get(id(player))
        if not item: continue
        career,rows,url=item
        if career is not None and int(career)>0:
            player["history_required_records"]=min(10,int(career))
            player["career_t20_matches_verified"]=int(career)
            player["career_t20_source"]=url
        elif career == 0:
            print(f"{player.get('name')}: Statsguru returned zero T20 matches; keeping the ten-record gate because existing sourced rows contradict zero.")
        existing={str(x.get("match_id") or (x.get("date","")+"|"+x.get("opponent",""))):x
                  for x in (player.get("recent_matches") or [])}
        for row in rows:
            key=str(row.get("match_id") or (row.get("date","")+"|"+row.get("opponent","")))
            old=existing.get(key,{})
            for field in ("date","opponent","competition","venue","format","source","match_id"):
                if row.get(field) and not old.get(field): old[field]=row[field]
            old.setdefault("batting",{}).update(row.get("batting") or {})
            old.setdefault("bowling",{}).update(row.get("bowling") or {})
            existing[key]=old
        player["recent_matches"]=sorted(existing.values(),key=lambda x:x.get("date") or "",reverse=True)[:10]
        if rows:
            player["history_source"]="ESPNcricinfo Statsguru + Cricbuzz scorecards + Cricsheet"
        added+=len(rows)
    data["espncricinfo_history_checked_at"]=datetime.now().astimezone().isoformat()
    data["espncricinfo_history_version"]=3
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"ESPNcricinfo fallback merged {added} match rows across {len(results)} players.")

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("ESPNcricinfo fallback failed safely: "+str(exc),file=sys.stderr)
        sys.exit(1)
