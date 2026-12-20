#!/usr/bin/env python3
"""Collect latest five exact-team H2H scorecards from Cricket Australia's official feeds."""
import json, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://apiv2.cricket.com.au/web"
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

def get_json(path,params=None):
    q=dict(params or {}); q.update({"jsconfig":"eccn:true","format":"json"})
    url=BASE+path+"?"+urllib.parse.urlencode(q)
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=45) as r: data=json.loads(r.read().decode("utf-8"))
    if not isinstance(data,dict) or data.get("responseError"): raise RuntimeError("Cricket Australia API returned an invalid response.")
    return data

def date_of(row): return str(row.get("startDateTime") or row.get("startDate") or "")[:10]

def parse_scorecard(row,card,target_date):
    f=card.get("fixture") or {}; date=date_of(row) or date_of(f)
    if not date or date>=target_date or row.get("isCompleted") is not True: return None
    home=f.get("homeTeam") or {}; away=f.get("awayTeam") or {}
    names=[str(home.get("name") or home.get("nameOverride") or ""),str(away.get("name") or away.get("nameOverride") or "")]
    if not all(names): return None
    ids={str(home.get("id") or f.get("homeTeamId") or ""):names[0],str(away.get("id") or f.get("awayTeamId") or ""):names[1]}
    inns=sorted(f.get("innings") or [],key=lambda x:int(x.get("inningNumber") or 0))
    inns=[x for x in inns if str(x.get("battingTeamId") or "") in ids][:2]
    if len(inns)!=2: return None
    scores=[]
    for inn in inns:
        runs=inn.get("runsScored",inn.get("totalRuns")); wk=inn.get("numberOfWicketsFallen",inn.get("wicketsLost")); overs=str(inn.get("oversBowled") or "")
        if runs is None or wk is None or not overs: return None
        scores.append(f"{int(runs)}/{int(wk)} ({overs})")
    venue=str((f.get("venue") or {}).get("name") or "")
    result=str(row.get("resultText") or f.get("resultText") or "No result")
    mid=str(row.get("id") or f.get("id") or "")
    if not mid: return None
    return {"date":date,"teams":names[0]+" vs "+names[1],"score":scores[0]+" vs "+scores[1],
            "result":result,"venue":venue or "Not listed","format":"T20",
            "competition":str((f.get("competition") or {}).get("name") or (f.get("tour") or {}).get("name") or ""),
            "source":BASE+"/views/scorecard?fixtureId="+urllib.parse.quote(mid),
            "match_id":"ca_fixture_"+mid,"source_name":"Cricket Australia official scorecard"}

def main():
    data=json.loads(DATA.read_text(encoding="utf-8")); target=data.get("target_match") or {}
    date=str(target.get("date") or ""); fid=str(target.get("cricket_australia_fixture_id") or "")
    if not date or not fid: raise RuntimeError("Target fixture date or official fixture ID is missing.")
    target_card=get_json("/views/scorecard",{"fixtureId":fid}); tf=target_card.get("fixture") or {}
    home=tf.get("homeTeam") or {}; away=tf.get("awayTeam") or {}
    ta=str(home.get("id") or tf.get("homeTeamId") or ""); tb=str(away.get("id") or tf.get("awayTeamId") or "")
    names=[str(home.get("name") or home.get("nameOverride") or ""),str(away.get("name") or away.get("nameOverride") or "")]
    if not ta or not tb or ta==tb or not all(names): raise RuntimeError("Official target scorecard does not identify both exact teams.")
    feed_a=get_json("/fixtures",{"teamId":ta,"isCompleted":"true","limit":500})
    feed_b=get_json("/fixtures",{"teamId":tb,"isCompleted":"true","limit":500})
    b_ids={str(x.get("id")) for x in (feed_b.get("fixtures") or [])}
    women="women" in names[0].casefold()
    candidates=[]
    for row in feed_a.get("fixtures") or []:
        if str(row.get("id") or "") not in b_ids: continue
        if row.get("isCompleted") is not True or bool(row.get("isWomensMatch"))!=women: continue
        if date_of(row)>=date or "t20" not in str(row.get("gameType") or "").casefold(): continue
        if {str(row.get("homeTeamId") or ""),str(row.get("awayTeamId") or "")}!={ta,tb}: continue
        candidates.append(row)
    candidates.sort(key=lambda x:str(x.get("startDateTime") or ""),reverse=True)
    found=[]
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs={pool.submit(get_json,"/views/scorecard",{"fixtureId":row.get("id")}):row for row in candidates[:20]}
        for future in as_completed(jobs):
            row=jobs[future]
            try:
                record=parse_scorecard(row,future.result(),date)
                if record: found.append(record)
            except Exception as exc: print("H2H scorecard "+str(row.get("id"))+" unavailable: "+str(exc)[:150],file=sys.stderr)
    found.sort(key=lambda x:x["date"],reverse=True); unique={}
    for x in found: unique.setdefault(x["match_id"],x)
    sample=list(unique.values())[:5]
    data["cricket_australia_h2h_checked_at"]=datetime.now(timezone.utc).isoformat()
    data["cricket_australia_h2h_source"]="Cricket Australia official team fixture feeds and scorecards"
    data["cricket_australia_h2h_records_found"]=len(unique)
    if len(sample)==5:
        data["h2h_last_5"]=sample; data["h2h_source"]="Cricket Australia official team fixture feeds and scorecards"
        print("Cricket Australia exact-team H2H sample: 5/5")
    else: print("Cricket Australia exact-team H2H sample incomplete: "+str(len(sample))+"/5; report remains blocked.")
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc: print("Cricket Australia H2H collector failed safely: "+str(exc),file=sys.stderr); sys.exit(1)
