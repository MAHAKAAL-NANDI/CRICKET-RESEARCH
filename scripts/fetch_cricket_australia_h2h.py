#!/usr/bin/env python3
"""Collect latest five exact-team T20 H2H scorecards from Cricket Australia's official API."""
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

def date_of(row):
    return str(row.get("startDateTime") or row.get("startDate") or "")[:10]

def parse_scorecard(row,card,target_date,target_ids,target_names):
    f=card.get("fixture") or {}; date=date_of(row) or date_of(f)
    if str(f.get("id") or "") != str(row.get("id") or ""): return None
    if card.get("dataSupport") and card["dataSupport"].get("isReliableData") is False: return None
    if not date or date>=target_date or row.get("isCompleted") is not True: return None
    if "t20" not in str(row.get("gameType") or f.get("gameType") or "").casefold(): return None
    home=card.get("homeTeam") or f.get("homeTeam") or {}; away=card.get("awayTeam") or f.get("awayTeam") or {}
    names=[str(home.get("nameOverride") or home.get("name") or ""),str(away.get("nameOverride") or away.get("name") or "")]
    ids=[str(home.get("id") or f.get("homeTeamId") or ""),str(away.get("id") or f.get("awayTeamId") or "")]
    if not all(names) or set(ids)!=set(target_ids): return None
    if {norm_team(x) for x in names}!={norm_team(x) for x in target_names}: return None
    id_to_name={ids[0]:names[0],ids[1]:names[1]}
    inns=sorted(f.get("innings") or [],key=lambda x:int(x.get("inningNumber") or 0))
    inns=[x for x in inns if str(x.get("battingTeamId") or "") in id_to_name][:2]
    if len(inns)!=2: return None
    sides=[]; scores=[]
    for inn in inns:
        tid=str(inn.get("battingTeamId") or "")
        runs=inn.get("runsScored",inn.get("totalRuns")); wk=inn.get("numberOfWicketsFallen",inn.get("wicketsLost")); overs=str(inn.get("oversBowled") or "")
        if runs is None or wk is None or not overs or tid not in id_to_name: return None
        sides.append(id_to_name[tid]); scores.append(f"{int(runs)}/{int(wk)} ({overs})")
    if norm_team(sides[0])==norm_team(sides[1]): return None
    result=str(row.get("resultText") or f.get("resultText") or "").strip()
    result=re.sub(r"\s+win\s+"," won ",result,flags=re.I)
    result=re.sub(r"\s+wins\s+"," won ",result,flags=re.I)
    venue=card.get("venue") or f.get("venue") or {}
    venue_name=str(venue.get("name") or venue.get("nameOverride") or "").strip()
    mid=str(row.get("id") or f.get("id") or "")
    if not mid or not venue_name: return None
    return {"date":date,"teams":sides[0]+" vs "+sides[1],"score":scores[0]+" vs "+scores[1],
            "result":result or "No result","venue":venue_name,"format":"T20",
            "competition":str((f.get("competition") or {}).get("name") or (f.get("tour") or {}).get("name") or "Big Bash League"),
            "source":BASE+"/views/scorecard?fixtureId="+urllib.parse.quote(mid)+"&jsconfig=eccn%3Atrue&format=json",
            "match_id":"ca_fixture_"+mid,"source_name":"Cricket Australia official scorecard"}

def main():
    data=json.loads(DATA.read_text(encoding="utf-8")); target=data.get("target_match") or {}
    date=str(target.get("date") or ""); fid=str(target.get("cricket_australia_fixture_id") or "")
    names=[str(target.get("team_1") or ""),str(target.get("team_2") or "")]
    if not date or not fid or not all(names): raise RuntimeError("Target fixture date, team names or official fixture ID is missing.")
    target_card,_=get_json("/views/scorecard",{"fixtureId":fid})
    tf=target_card.get("fixture") or {}; home=target_card.get("homeTeam") or tf.get("homeTeam") or {}; away=target_card.get("awayTeam") or tf.get("awayTeam") or {}
    ids=[str(target.get("home_team_id") or home.get("id") or tf.get("homeTeamId") or ""),
         str(target.get("away_team_id") or away.get("id") or tf.get("awayTeamId") or "")]
    official_names=[str(home.get("nameOverride") or home.get("name") or names[0]),
                    str(away.get("nameOverride") or away.get("name") or names[1])]
    if not all(ids) or len(set(ids))!=2 or {norm_team(x) for x in official_names}!={norm_team(x) for x in names}:
        raise RuntimeError("Official target scorecard and selected schedule do not match the two target teams.")
    feed_a,url_a=get_json("/fixtures",{"teamId":ids[0],"isCompleted":"true","limit":500})
    feed_b,url_b=get_json("/fixtures",{"teamId":ids[1],"isCompleted":"true","limit":500})
    b_ids={str(x.get("id")) for x in (feed_b.get("fixtures") or [])}
    candidates=[]
    for row in feed_a.get("fixtures") or []:
        if str(row.get("id") or "") not in b_ids: continue
        if row.get("isCompleted") is not True or date_of(row)>=date: continue
        if "t20" not in str(row.get("gameType") or "").casefold(): continue
        if {str(row.get("homeTeamId") or ""),str(row.get("awayTeamId") or "")}!=set(ids): continue
        candidates.append(row)
    candidates.sort(key=lambda x:str(x.get("startDateTime") or ""),reverse=True)
    found=[]; failures=[]
    def fetch(row):
        card,_=get_json("/views/scorecard",{"fixtureId":row.get("id")})
        return parse_scorecard(row,card,date,ids,names)
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs={pool.submit(fetch,row):row for row in candidates[:30]}
        for future in as_completed(jobs):
            try:
                record=future.result()
                if record: found.append(record)
            except Exception as exc: failures.append(str(jobs[future].get("id"))+": "+str(exc)[:150])
    found.sort(key=lambda x:x["date"],reverse=True); merged={}
    for row in found+(data.get("h2h_last_5") or []):
        sides=tuple(sorted(norm_team(x) for x in str(row.get("teams") or "").split(" vs ")))
        scores=[]
        for part in str(row.get("score") or "").split(" vs "):
            m=re.match(r"\s*(\d+)",part)
            if m: scores.append(int(m.group(1)))
        if sides==tuple(sorted(norm_team(x) for x in names)) and len(scores)==2 and row.get("date") and str(row.get("date")) < date:
            merged.setdefault((row["date"],sides,tuple(sorted(scores))),row)
    sample=sorted(merged.values(),key=lambda x:x["date"],reverse=True)[:5]
    data["cricket_australia_h2h_checked_at"]=datetime.now(timezone.utc).isoformat()
    data["cricket_australia_h2h_source"]=[url_a,url_b]
    data["cricket_australia_h2h_candidates"]=len(candidates)
    data["cricket_australia_h2h_scorecards_found"]=len(found)
    data["cricket_australia_h2h_failures"]=failures[:10]
    data["h2h_last_5"]=sample
    data["h2h_last_5_source"]="Cricket Australia official team fixture feeds and scorecards"
    if len(sample)==5: print("Cricket Australia exact-team H2H sample: 5/5.")
    else: print("Cricket Australia exact-team H2H sample incomplete: "+str(len(sample))+"/5; report remains blocked.")
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc: print("Cricket Australia H2H collector failed safely: "+str(exc),file=sys.stderr); sys.exit(1)
