#!/usr/bin/env python3
"""Refresh team form, head-to-head and venue panels from one Cricbuzz series call."""
import json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://api.api.sh/cricbuzz/v1"

def api_series(series_id):
    key=os.getenv("APISH_API_KEY","").strip()
    if not key:
        raise RuntimeError("APISH_API_KEY is missing; keeping previously sourced sections.")
    url=BASE+"/series?"+urllib.parse.urlencode({"series_id":int(series_id)})
    req=urllib.request.Request(url,headers={"x-api-key":key,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=90) as response:
        payload=json.loads(response.read().decode("utf-8"))
    if payload.get("success") is False:
        raise RuntimeError(str(payload.get("error") or "Cricbuzz series request failed"))
    return payload.get("data") if isinstance(payload.get("data"),dict) else payload

def score_of(team):
    innings=team.get("innings") or []
    scores=[]
    for inn in innings:
        if isinstance(inn,str):
            scores.append(inn); continue
        score=inn.get("score") or inn.get("score_text")
        if not score and inn.get("runs") is not None:
            score=str(inn.get("runs"))+(("/"+str(inn.get("wickets"))) if inn.get("wickets") is not None else "")+((" ("+str(inn.get("overs"))+")") if inn.get("overs") else "")
        if score: scores.append(str(score))
    return " & ".join(scores)

def date_of(match):
    value=match.get("start_time") or match.get("date") or ""
    try:
        return datetime.fromisoformat(str(value).replace("Z","+00:00")).date().isoformat()
    except ValueError:
        return str(match.get("group") or value)[:10]

def completed_t20(match):
    state=str(match.get("state") or "").casefold()
    fmt=str(match.get("format") or "").casefold()
    return state in {"complete","completed","result"} and fmt in {"t20","t20i"}

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target=data.get("target_match") or {}
    series_id=target.get("cricbuzz_series_id") or os.getenv("CRICBUZZ_SERIES_ID")
    if not series_id:
        raise RuntimeError("target_match.cricbuzz_series_id is missing.")
    payload=api_series(series_id)
    matches=payload.get("matches") or []
    if not isinstance(matches,list) or not matches:
        raise RuntimeError("Cricbuzz series response contains no matches.")
    team_names=[str(t.get("name") or "") for t in data.get("teams",[])[:2]]
    ground=str(target.get("venue") or "").split(",")[0].strip().casefold()
    records=[]
    for m in matches:
        if not completed_t20(m): continue
        t1=m.get("team1") or {}; t2=m.get("team2") or {}
        n1=str(t1.get("name") or "").strip(); n2=str(t2.get("name") or "").strip()
        if not n1 or not n2: continue
        v=m.get("venue") or {}
        venue=" ".join(x for x in (v.get("ground"),v.get("city")) if x)
        s1=score_of(t1); s2=score_of(t2)
        records.append({
            "date":date_of(m),"teams":n1+" vs "+n2,
            "score":(s1+" vs "+s2).strip(" vs") if s1 or s2 else "",
            "result":str(m.get("status") or ""),
            "venue":venue,"format":str(m.get("format") or "T20"),
            "competition":str(m.get("series_name") or payload.get("name") or ""),
            "source":str(m.get("url") or payload.get("url") or ""),
            "match_id":str(m.get("match_id") or ""),
            "_team1":n1,"_team2":n2,"_score1":s1,"_score2":s2,
        })
    records.sort(key=lambda x:x.get("date") or "",reverse=True)
    if not records:
        raise RuntimeError("No completed T20 results found in the Cricbuzz series response.")
    # Team form: same series request covers both teams, so no per-team calls are needed.
    team_form={}
    for team in team_names:
        rows=[]
        for r in records:
            if team.casefold() not in (r["_team1"].casefold(),r["_team2"].casefold()): continue
            own=r["_score1"] if r["_team1"].casefold()==team.casefold() else r["_score2"]
            opp=r["_score2"] if r["_team1"].casefold()==team.casefold() else r["_score1"]
            won=team.casefold() in r["result"].casefold().split(" won")[0] if " won" in r["result"].casefold() else False
            result="Won" if won else ("Lost" if " won" in r["result"].casefold() else r["result"])
            opponent=r["_team2"] if r["_team1"].casefold()==team.casefold() else r["_team1"]
            rows.append({"date":r["date"],"opponent":opponent,"score":own,"opponent_score":opp,"result":result,"source":r["source"]})
            if len(rows)==5: break
        if rows: team_form[team]=rows
    if team_form: data["team_last_5"]=team_form
    # H2H from exact team names; preserve older verified meetings if series contains fewer than five.
    a,b=[x.casefold() for x in team_names]
    h2h=[{k:r[k] for k in ("date","teams","score","result","venue","source")} for r in records
         if {r["_team1"].casefold(),r["_team2"].casefold()}=={a,b}]
    old=data.get("h2h_last_5") or []
    by_key={(x.get("date"),x.get("teams")):x for x in old}
    for x in h2h: by_key[(x.get("date"),x.get("teams"))]=x
    merged=sorted(by_key.values(),key=lambda x:x.get("date") or "",reverse=True)
    if len(merged)>=5: data["h2h_last_5"]=merged[:5]
    # Venue panel: only exact-ground matches, merge with already verified history.
    venue_rows=[{k:r[k] for k in ("date","teams","score","result","venue","format","competition","source","match_id")}
                for r in records if ground and ground in r["venue"].casefold() and r["score"] and r["result"]]
    old_venue=data.get("venue_last_10_matches") or []
    vmap={(x.get("date"),x.get("teams")):x for x in old_venue}
    for x in venue_rows: vmap[(x.get("date"),x.get("teams"))]=x
    merged_venue=sorted(vmap.values(),key=lambda x:x.get("date") or "",reverse=True)
    if len(merged_venue)>=10: data["venue_last_10_matches"]=merged_venue[:10]
    # A same-ground sample is verified only when five completed T20 scorecards exist.
    if len(venue_rows)>=5:
        by_team={}
        for team in team_names:
            rows=[]
            for r in records:
                if ground not in r["venue"].casefold() or not r["score"] or not r["result"]:
                    continue
                if team.casefold() not in (r["_team1"].casefold(),r["_team2"].casefold()):
                    continue
                own=r["_score1"] if r["_team1"].casefold()==team.casefold() else r["_score2"]
                opp=r["_score2"] if r["_team1"].casefold()==team.casefold() else r["_score1"]
                opponent=r["_team2"] if r["_team1"].casefold()==team.casefold() else r["_team1"]
                won=team.casefold() in r["result"].casefold().split(" won")[0] if " won" in r["result"].casefold() else False
                rows.append({"date":r["date"],"opponent":opponent,"score":own,"opponent_score":opp,
                             "result":"Won" if won else ("Lost" if " won" in r["result"].casefold() else r["result"]),
                             "source":r["source"]})
                if len(rows)==5: break
            by_team[team]=rows
        data["same_ground_last_5"]={"verified":True,"source":str(payload.get("url") or "API.SH Cricbuzz /series"),
                                    "matches":venue_rows[:5],"by_team":by_team}
    data["sections_refreshed_at"]=datetime.now(timezone.utc).isoformat()
    data["sections_refresh_source"]=str(payload.get("url") or "API.SH Cricbuzz /series")
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Series source fetched once: {len(records)} completed T20 results; team form={sum(len(v) for v in team_form.values())} rows; H2H={len(h2h)} new; venue={len(venue_rows)} new; venue total={len(merged_venue)}.")
if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Section refresh failed safely: "+str(exc),file=sys.stderr)
        sys.exit(1)
