#!/usr/bin/env python3
"""Refresh both target teams' last five same-format matches from Cricket Australia."""
import json, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://apiv2.cricket.com.au/web"
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"

def norm(value):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",str(value or "").casefold()).split())

def norm_team(value):
    value=str(value or "").strip()
    if re.search(r"\s+women$",value,flags=re.I): return norm(value)
    return norm(re.sub(r"\s+men$","",value,flags=re.I))

def get_json(path,params=None):
    q=dict(params or {}); q.update({"jsconfig":"eccn:true","format":"json"})
    url=BASE+path+"?"+urllib.parse.urlencode(q)
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=45) as r: data=json.loads(r.read().decode("utf-8"))
    if not isinstance(data,dict) or data.get("responseError"): raise RuntimeError("Cricket Australia API returned an invalid response.")
    return data,url

def format_matches(game_type,target_format):
    g=str(game_type or "").casefold()
    f=str(target_format or "T20").upper()
    if f in ("T20","T20I"): return "t20" in g
    if f in ("ODI","WODI"): return "odi" in g or "one day" in g
    if f in ("TEST","WTEST"): return "test" in g
    return False

def parse_team_form(row,card,target_date,team_id,target_name,target_format):
    f=card.get("fixture") or {}
    if str(f.get("id") or "")!=str(row.get("id") or ""): return None
    date=str(row.get("startDateTime") or f.get("startDateTime") or "")[:10]
    if not date or date>=target_date or row.get("isCompleted") is not True: return None
    if not format_matches(row.get("gameType") or f.get("gameType"),target_format): return None
    home=card.get("homeTeam") or f.get("homeTeam") or {}; away=card.get("awayTeam") or f.get("awayTeam") or {}
    home_id=str(home.get("id") or f.get("homeTeamId") or "")
    away_id=str(away.get("id") or f.get("awayTeamId") or "")
    if str(team_id) not in (home_id,away_id) or not home_id or not away_id: return None
    names={home_id:str(home.get("nameOverride") or home.get("name") or ""),
           away_id:str(away.get("nameOverride") or away.get("name") or "")}
    if not names.get(home_id) or not names.get(away_id): return None
    if norm_team(names[str(team_id)])!=norm_team(target_name): return None
    opponent_id=away_id if home_id==str(team_id) else home_id
    innings=sorted(f.get("innings") or [],key=lambda x:int(x.get("inningNumber") or 0))
    innings=[x for x in innings if str(x.get("battingTeamId") or "") in names][:2]
    if len(innings)!=2: return None
    scores={}
    for inn in innings:
        tid=str(inn.get("battingTeamId") or "")
        runs=inn.get("runsScored",inn.get("totalRuns"))
        wickets=inn.get("numberOfWicketsFallen",inn.get("wicketsLost"))
        overs=str(inn.get("oversBowled") or "")
        if runs is None or wickets is None or not overs: return None
        scores[tid]=f"{int(runs)}/{int(wickets)} ({overs})"
    if str(team_id) not in scores or opponent_id not in scores: return None
    winner_id=""
    if home.get("isMatchWinner"): winner_id=home_id
    elif away.get("isMatchWinner"): winner_id=away_id
    result="Won" if winner_id==str(team_id) else ("Lost" if winner_id else str(row.get("resultText") or "No result"))
    venue=card.get("venue") or f.get("venue") or {}
    mid=str(row.get("id") or "")
    if not mid or not venue.get("name"): return None
    return {"date":date,"opponent":names[opponent_id],"score":scores[str(team_id)],
            "opponent_score":scores[opponent_id],"result":result,"venue":str(venue.get("name")),
            "competition":str((f.get("competition") or {}).get("name") or (row.get("tour") or {}).get("name") or ""),
            "format":str(row.get("gameType") or target_format),"source":BASE+"/views/scorecard?fixtureId="+urllib.parse.quote(mid)+"&jsconfig=eccn%3Atrue&format=json",
            "match_id":"ca_fixture_"+mid,"source_name":"Cricket Australia official scorecard"}

def main():
    data=json.loads(DATA.read_text(encoding="utf-8")); target=data.get("target_match") or {}
    date=str(target.get("date") or ""); fid=str(target.get("cricket_australia_fixture_id") or "")
    target_names=[str(target.get("team_1") or ""),str(target.get("team_2") or "")]
    target_format=str(target.get("format") or "T20")
    if not date or not fid or not all(target_names): raise RuntimeError("Target fixture identity is incomplete.")
    target_card,_=get_json("/views/scorecard",{"fixtureId":fid})
    tf=target_card.get("fixture") or {}
    ids=[str(target.get("home_team_id") or (target_card.get("homeTeam") or {}).get("id") or tf.get("homeTeamId") or ""),
         str(target.get("away_team_id") or (target_card.get("awayTeam") or {}).get("id") or tf.get("awayTeamId") or "")]
    names=[str((target_card.get("homeTeam") or {}).get("nameOverride") or (target_card.get("homeTeam") or {}).get("name") or target_names[0]),
           str((target_card.get("awayTeam") or {}).get("nameOverride") or (target_card.get("awayTeam") or {}).get("name") or target_names[1])]
    if not all(ids) or len(set(ids))!=2 or {norm_team(x) for x in names}!={norm_team(x) for x in target_names}:
        raise RuntimeError("Official target scorecard does not match the selected fixture's IDs and names.")
    feeds={}
    for team_id in ids:
        payload,url=get_json("/fixtures",{"teamId":team_id,"isCompleted":"true","limit":500})
        feeds[team_id]=payload.get("fixtures") or []
    refreshed={}; errors=[]
    def fetch(row,team_id,target_name):
        card,_=get_json("/views/scorecard",{"fixtureId":row.get("id")})
        return parse_team_form(row,card,date,team_id,target_name,target_format)
    for team_id,target_name in zip(ids,names):
        rows=[r for r in feeds[team_id] if r.get("isCompleted") is True and str(r.get("startDateTime") or "")[:10]<date and format_matches(r.get("gameType"),target_format)]
        rows.sort(key=lambda x:str(x.get("startDateTime") or ""),reverse=True)
        found=[]
        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs={pool.submit(fetch,row,team_id,target_name):row for row in rows[:20]}
            for future in as_completed(jobs):
                try:
                    record=future.result()
                    if record: found.append(record)
                except Exception as exc: errors.append(str(jobs[future].get("id"))+": "+str(exc)[:120])
        found.sort(key=lambda x:x["date"],reverse=True)
        unique={}
        for row in found: unique.setdefault(row["match_id"],row)
        refreshed[target_name]=list(unique.values())[:5]
    data["team_last_5"]=refreshed
    data["team_last_5_source"]="Cricket Australia official team fixture feeds and scorecards"
    data["cricket_australia_team_form_checked_at"]=datetime.now(timezone.utc).isoformat()
    data["cricket_australia_team_form_counts"]={k:len(v) for k,v in refreshed.items()}
    data["cricket_australia_team_form_errors"]=errors[:10]
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    for team,rows in refreshed.items(): print(team+": "+str(len(rows))+"/5 official recent matches.")
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc: print("Cricket Australia team-form collector failed safely: "+str(exc),file=sys.stderr); sys.exit(1)
