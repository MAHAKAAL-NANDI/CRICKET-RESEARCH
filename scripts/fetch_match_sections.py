#!/usr/bin/env python3
"""Refresh form, H2H, venue and player records from a small set of Cricbuzz API calls."""
import json, os, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://api.api.sh/cricbuzz/v1"

def api_get(path, params):
    key=os.getenv("APISH_API_KEY","").strip()
    if not key: raise RuntimeError("APISH_API_KEY is missing.")
    url=BASE+path+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={"x-api-key":key,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=90) as response:
        payload=json.loads(response.read().decode("utf-8"))
    if payload.get("success") is False:
        raise RuntimeError(str(payload.get("error") or path+" request failed"))
    return payload.get("data") if isinstance(payload.get("data"),dict) else payload

def norm(value):
    return re.sub(r"[^a-z0-9]+"," ",str(value or "").casefold()).strip()

def score_of(team):
    innings=team.get("innings") or []
    scores=[]
    for inn in innings:
        if isinstance(inn,str):
            scores.append(inn); continue
        score=inn.get("score") or inn.get("score_text")
        if not score and inn.get("runs") is not None:
            score=str(inn.get("runs"))+(("/"+str(inn.get("wickets"))) if inn.get("wickets") is not None else "")+((" ("+str(inn.get("overs"))+")") if inn.get("overs") else "")
        if score is not None: scores.append(str(score))
    return " & ".join(scores)

def date_of(match):
    value=match.get("start_time") or match.get("date") or ""
    try: return datetime.fromisoformat(str(value).replace("Z","+00:00")).date().isoformat()
    except ValueError: return str(match.get("group") or value)

def is_t20(match):
    return str(match.get("format") or "").casefold() in {"t20","t20i"}

def is_complete(match):
    state=str(match.get("state") or match.get("status") or "").casefold()
    return any(x in state for x in ("complete","won by","tied","no result","abandoned"))

def to_record(match):
    t1=match.get("team1") or {}; t2=match.get("team2") or {}
    n1=str(t1.get("name") or "").strip(); n2=str(t2.get("name") or "").strip()
    if not n1 or not n2: return None
    venue=match.get("venue") or {}
    if isinstance(venue,str): venue={"ground":venue}
    ground=" ".join(x for x in (venue.get("ground"),venue.get("city")) if x)
    s1=score_of(t1); s2=score_of(t2)
    score=(s1+" vs "+s2).strip(" vs") if s1 or s2 else ""
    return {"date":date_of(match),"teams":n1+" vs "+n2,"score":score,
            "result":str(match.get("status") or match.get("result_text") or ""),
            "venue":ground,"format":str(match.get("format") or "T20"),
            "competition":str(match.get("series_name") or ""),
            "source":str(match.get("url") or ""),"match_id":str(match.get("match_id") or ""),
            "_team1":n1,"_team2":n2,"_score1":s1,"_score2":s2}

def winner_for(result):
    s=str(result or "").casefold()
    return s.split(" won")[0] if " won" in s else ""

def team_form_from_records(team, records):
    rows=[]
    for r in records:
        if team.casefold() not in (r["_team1"].casefold(),r["_team2"].casefold()): continue
        own=r["_score1"] if r["_team1"].casefold()==team.casefold() else r["_score2"]
        opp=r["_score2"] if r["_team1"].casefold()==team.casefold() else r["_score1"]
        opponent=r["_team2"] if r["_team1"].casefold()==team.casefold() else r["_team1"]
        winner=winner_for(r["result"])
        result="Won" if winner and team.casefold() in winner else ("Lost" if winner else r["result"])
        rows.append({"date":r["date"],"opponent":opponent,"score":own,"opponent_score":opp,
                     "result":result,"source":r["source"]})
        if len(rows)==5: break
    return rows

def enrich_player_scorecards(data, matches):
    teams=data.get("teams",[])[:2]
    players={}
    for team in teams:
        for p in team.get("players",[]):
            if not p.get("name"): continue
            pid=str(p.get("player_id") or "")
            players[pid]=p if pid else p
            players["name:"+norm(p["name"])]=p
    wanted={id(p):p for p in players.values()}
    match_ids=sorted({int(m.get("match_id")) for m in matches if str(m.get("match_id") or "").isdigit()})
    if not match_ids: return 0
    def fetch(mid): return mid,api_get("/scorecard",{"match_id":mid})
    found=0
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures=[pool.submit(fetch,mid) for mid in match_ids]
        for future in as_completed(futures):
            try: mid,card=future.result()
            except Exception as exc:
                print("Scorecard unavailable for one series match: "+str(exc),file=sys.stderr); continue
            header=card.get("header") or {}
            t1=(header.get("team1") or {}).get("name") or ""
            t2=(header.get("team2") or {}).get("name") or ""
            if not t1 or not t2: continue
            date=date_of(header) if header.get("start_time") else next((date_of(m) for m in matches if str(m.get("match_id"))==str(mid)),"")
            venue=header.get("venue") or {}
            venue_name=" ".join(x for x in (venue.get("ground"),venue.get("city")) if x) if isinstance(venue,dict) else str(venue)
            source=str(card.get("url") or next((m.get("url") for m in matches if str(m.get("match_id"))==str(mid)),""))
            recs={}
            for inn in card.get("innings") or []:
                for item in inn.get("batting") or []:
                    p=players.get(str(item.get("player_id") or "")) or players.get("name:"+norm(item.get("name")))
                    if not p: continue
                    rec=recs.setdefault(id(p),{"date":date,"opponent":t2 if norm(t1)==norm(next((t.get("name") for t in teams if norm(t.get("name")) in (norm(t1),norm(t2))),"")) else t1,
                        "competition":str(header.get("series_name") or card.get("series_name") or "T20"),
                        "venue":venue_name,"format":str(header.get("format") or "T20"),"source":source,
                        "match_id":str(mid),"batting":{},"bowling":{}})
                    rec["batting"]={"runs":item.get("runs"),"balls":item.get("balls"),"fours":item.get("fours"),
                                    "sixes":item.get("sixes"),"dismissal":item.get("dismissal") or ""}
                for item in inn.get("bowling") or []:
                    p=players.get(str(item.get("player_id") or "")) or players.get("name:"+norm(item.get("name")))
                    if not p: continue
                    rec=recs.setdefault(id(p),{"date":date,"opponent":t2 if norm(t1)==norm(next((t.get("name") for t in teams if norm(t.get("name")) in (norm(t1),norm(t2))),"")) else t1,
                        "competition":str(header.get("series_name") or card.get("series_name") or "T20"),
                        "venue":venue_name,"format":str(header.get("format") or "T20"),"source":source,
                        "match_id":str(mid),"batting":{},"bowling":{}})
                    rec["bowling"]={"overs":item.get("overs"),"maidens":item.get("maidens"),"runs":item.get("runs"),
                                    "wickets":item.get("wickets"),"economy":item.get("economy")}
            for p in wanted.values():
                rec=recs.get(id(p))
                if not rec: continue
                existing={str(x.get("match_id") or x.get("date")):x for x in (p.get("recent_matches") or [])}
                old=existing.get(str(mid),{})
                for field in ("date","opponent","competition","venue","format","source"):
                    if not old.get(field): old[field]=rec.get(field)
                old.setdefault("batting",{}).update(rec.get("batting") or {})
                old.setdefault("bowling",{}).update(rec.get("bowling") or {})
                existing[str(mid)]=old
                p["recent_matches"]=sorted(existing.values(),key=lambda x:x.get("date") or "",reverse=True)[:10]
                p["history_source"]="Cricbuzz full scorecards + Cricsheet ball-by-ball archives"
                found+=1
    print(f"Player histories enriched from {len(match_ids)} completed team scorecards ({found} player-match rows).")
    return found

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target=data.get("target_match") or {}
    series_id=target.get("cricbuzz_series_id") or os.getenv("CRICBUZZ_SERIES_ID")
    if not series_id: raise RuntimeError("target_match.cricbuzz_series_id is missing.")
    payload=api_get("/series",{"series_id":int(series_id)})
    matches=payload.get("matches") or []
    if not isinstance(matches,list) or not matches: raise RuntimeError("Cricbuzz series response contains no matches.")
    teams=data.get("teams",[])[:2]
    team_names=[str(t.get("name") or "") for t in teams]
    completed=[m for m in matches if is_t20(m) and is_complete(m)]
    records=[r for m in completed if (r:=to_record(m))]
    records.sort(key=lambda x:x.get("date") or "",reverse=True)
    if not records: raise RuntimeError("No completed T20 results found in the Cricbuzz series response.")

    # All-time team form and head-to-head use two team-results calls, not one call per match.
    team_ids={}
    for m in matches:
        for t in (m.get("team1") or {},m.get("team2") or {}):
            if str(t.get("name") or "").casefold() in [x.casefold() for x in team_names] and t.get("id"):
                team_ids[str(t.get("name"))]=int(t["id"])
    team_results={}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(api_get,"/team-matches",{"team_id":tid,"type":"results"}):name for name,tid in team_ids.items()}
        for future in as_completed(futures):
            name=futures[future]
            try: team_results[name]=future.result().get("matches") or []
            except Exception as exc: print(f"Team results unavailable for {name}: {exc}",file=sys.stderr)
    team_form={}
    for name in team_names:
        rows=[to_record(m) for m in team_results.get(name,[]) if is_t20(m) and is_complete(m)]
        rows=[r for r in rows if r]
        rows.sort(key=lambda x:x.get("date") or "",reverse=True)
        form=team_form_from_records(name,rows)
        if not form: form=team_form_from_records(name,records)
        if form: team_form[name]=form
    if team_form: data["team_last_5"]=team_form

    if len(team_results)==2:
        maps=[]
        for name in team_names:
            maps.append({str(m.get("match_id")):m for m in team_results.get(name,[]) if is_t20(m) and is_complete(m) and m.get("match_id")})
        common=set(maps[0]) & set(maps[1])
        h2h=[]
        for mid in common:
            r=to_record(maps[0][mid])
            if r: h2h.append({k:r[k] for k in ("date","teams","score","result","venue","source")})
        h2h.sort(key=lambda x:x.get("date") or "",reverse=True)
        old=data.get("h2h_last_5") or []
        by_key={(x.get("date"),x.get("teams")):x for x in old}
        for x in h2h: by_key[(x.get("date"),x.get("teams"))]=x
        merged=sorted(by_key.values(),key=lambda x:x.get("date") or "",reverse=True)
        if len(merged)>=5: data["h2h_last_5"]=merged[:5]

    # Scorecards supply exact batter/bowler figures for the target squads in parallel.
    target_team_set={x.casefold() for x in team_names}
    team_matches=[m for m in completed if any(str((m.get(k) or {}).get("name") or "").casefold() in target_team_set for k in ("team1","team2"))]
    enrich_player_scorecards(data,team_matches)

    # One target scorecard yields the venue ID; one venue call returns ground records and T20 profile.
    venue_payload={}
    target_mid=str(target.get("cricbuzz_match_id") or "")
    try:
        target_card=api_get("/scorecard",{"match_id":int(target_mid)})
        v=(target_card.get("header") or {}).get("venue") or {}
        venue_id=v.get("id") if isinstance(v,dict) else None
        if venue_id:
            venue_payload=api_get("/venue",{"venue_id":int(venue_id)})
            stats=(venue_payload.get("records") or {}).get("t20")
            if stats: data["ground_stats"]={"t20":stats,"venue_id":venue_id,"source":venue_payload.get("url")}
    except Exception as exc:
        print("Venue detail lookup unavailable; using series sample: "+str(exc),file=sys.stderr)

    # Exact-ground filter is shared by both venue panels. Never mix in old records
    # from another ground or mark a partial sample as a verified last-five.
    venue_ground=norm(str(target.get("venue") or "").split(",")[0])
    venue_rows=[]
    def exact_ground(record):
        actual=norm(record.get("venue") or "")
        expected=venue_ground
        return bool(expected and actual and (actual==expected or actual.startswith(expected+" ")))
    for r in records:
        if exact_ground(r) and is_t20(r) and r["score"] and r["result"]:
            venue_rows.append({k:r[k] for k in ("date","teams","score","result","venue","format","competition","source","match_id")})
    for m in venue_payload.get("matches") or []:
        if not is_t20(m) or not is_complete(m): continue
        r=to_record(m)
        if r and exact_ground(r) and r["score"] and r["result"]:
            venue_rows.append({k:r[k] for k in ("date","teams","score","result","venue","format","competition","source","match_id")})
    # Retain only previously sourced records for this exact ground and valid completed T20 rows.
    prior_venue=[]
    for x in data.get("venue_last_10_matches") or []:
        if exact_ground(x) and str(x.get("format") or "T20").casefold() in {"t20","t20i"} and x.get("score") and x.get("result"):
            prior_venue.append(x)
    vmap={(x.get("date"),x.get("teams")):x for x in prior_venue}
    for x in venue_rows: vmap[(x.get("date"),x.get("teams"))]=x
    merged_venue=sorted(vmap.values(),key=lambda x:x.get("date") or "",reverse=True)
    if len(merged_venue)>=10: data["venue_last_10_matches"]=merged_venue[:10]
    else: print(f"Venue last-10 remains incomplete: {len(merged_venue)}/10 exact-ground completed T20 results.")

    # Same-ground last-five is verified only with five unique exact-ground matches.
    unique_venue={(x.get("date"),x.get("teams")):x for x in venue_rows}
    exact_venue_rows=sorted(unique_venue.values(),key=lambda x:x.get("date") or "",reverse=True)
    if len(exact_venue_rows)>=5:
        by_team={}
        for team in team_names:
            rows=[]
            for r in sorted(venue_rows,key=lambda x:x.get("date") or "",reverse=True):
                sides=str(r.get("teams") or "").split(" vs ")
                if len(sides)!=2 or team.casefold() not in [s.casefold() for s in sides]: continue
                opponent=sides[1] if sides[0].casefold()==team.casefold() else sides[0]
                winner=winner_for(r.get("result"))
                result="Won" if winner and team.casefold() in winner else ("Lost" if winner else r.get("result"))
                scores=str(r.get("score") or "").split(" vs ")
                own=scores[0] if sides[0].casefold()==team.casefold() and scores else (scores[1] if len(scores)>1 else "")
                opp=scores[1] if sides[0].casefold()==team.casefold() and len(scores)>1 else (scores[0] if scores else "")
                rows.append({"date":r.get("date"),"opponent":opponent,"score":own,"opponent_score":opp,
                             "result":result,"source":r.get("source")})
                if len(rows)==5: break
            by_team[team]=rows
        data["same_ground_last_5"]={"verified":True,"source":str(venue_payload.get("url") or payload.get("url") or "Cricbuzz verified series scorecards"),
                                    "matches":exact_venue_rows[:5],"by_team":by_team}
    data["sections_refreshed_at"]=datetime.now(timezone.utc).isoformat()
    data["sections_refresh_source"]=str(payload.get("url") or "API.SH Cricbuzz /series")
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Section refresh: {len(records)} series results; {sum(len(v) for v in team_form.values())} team-form rows; H2H from team results; {len(exact_venue_rows)} exact-ground venue results; venue sample total={len(merged_venue)}.")

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Section refresh failed safely: "+str(exc),file=sys.stderr)
        sys.exit(1)
