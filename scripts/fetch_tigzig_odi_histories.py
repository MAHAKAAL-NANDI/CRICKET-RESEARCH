#!/usr/bin/env python3
"""Sourced ODI recent-player-history collector using TigZig's public Cricsheet SQL API."""
import json, re, sys, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

DATA=Path(__file__).resolve().parents[1]/"data"/"research.json"
API="https://db-mcp.tigzig.com/v1/query/postgres"
API_DUCKDB="https://db-mcp.tigzig.com/v1/query/duckdb"
SOURCE="https://db-mcp.tigzig.com/docs (Cricsheet-derived; ODC-BY 1.0)"

def norm(v):
    value=re.sub(r"\s*\([^)]*\)\s*$","",str(v or "")).casefold().strip()
    value=re.sub(r"\s+(women|womens|female|men|mens|male)$","",value)
    return " ".join(value.split())
def qi(v): return '"' + str(v).replace('"','""') + '"'
def lit(v): return "'" + str(v).replace("'","''") + "'"
def query(sql):
    req=urllib.request.Request(API,data=json.dumps({"sql":sql,"format":"json"}).encode(),headers={"Content-Type":"application/json","User-Agent":"NandiCricketResearch/1.0"},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=45) as r: result=json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        body=exc.read(2000).decode("utf-8","replace").replace("\n"," ")
        if exc.code == 400 and '"hint"' in body and "DuckDB" in body:
            fallback=urllib.request.Request(API_DUCKDB,data=json.dumps({"sql":sql,"format":"json"}).encode(),headers={"Content-Type":"application/json","User-Agent":"NandiCricketResearch/1.0"},method="POST")
            try:
                with urllib.request.urlopen(fallback,timeout=45) as response: result=json.loads(response.read().decode())
            except urllib.error.HTTPError as fallback_exc:
                detail=fallback_exc.read(2000).decode("utf-8","replace").replace("\n"," ")
                raise RuntimeError(f"TigZig Postgres rejected query ({body}); DuckDB fallback HTTP {fallback_exc.code}: {detail}") from fallback_exc
        else:
            raise RuntimeError(f"TigZig HTTP {exc.code}: {body}") from exc
    if not isinstance(result,dict) or result.get("truncated") or result.get("format")!="json" or result.get("error"):
        raise RuntimeError("TigZig SQL returned invalid, truncated, or failed data.")
    return result
def cols(table):
    # Read one row to obtain the published column list. LIMIT 0 is rejected
    # by the hosted SQL guard on some engine versions despite being valid SQL.
    return [str(name) for name in query("SELECT * FROM "+qi(table)+" LIMIT 1").get("columns",[]) if name]
def pick(candidates, available, required=True):
    bylow={x.casefold():x for x in available}
    for x in candidates:
        if x.casefold() in bylow: return bylow[x.casefold()]
    if required: raise RuntimeError("Schema column missing: "+"/".join(candidates))
    return None
def ref(alias,column): return alias+"."+qi(column) if column else "NULL"
def player_query(name,bc,mc,date):
    """Fetch the latest ten match IDs, then only this player's deliveries for those matches."""
    p=lit(name)
    match_sql=(
        "SELECT DISTINCT m.match_id, m.start_date AS date, m.team1, m.team2, "
        "m.venue, m.event, m.winner, m.outcome "
        "FROM match_info_odi_women m JOIN ball_by_ball_odi_women b "
        "ON b.match_id=m.match_id WHERE (b.striker="+p+" OR b.bowler="+p+") "
        "AND m.start_date < "+lit(date)+" ORDER BY date DESC LIMIT 10"
    )
    match_result=query(match_sql)
    matches=[dict(zip(match_result.get("columns") or [],row)) for row in match_result.get("rows") or []]
    if not matches:
        return []
    ids=",".join(str(int(row.get("match_id"))) for row in matches if str(row.get("match_id") or "").isdigit())
    if not ids:
        return []
    ball_sql=(
        "SELECT match_id, striker, bowler, runs_off_bat, extras, wides, noballs, "
        "byes, legbyes, wicket_type, other_wicket_type, player_out, non_boundary, "
        "innings, over_no, delivery_in_over FROM ball_by_ball_odi_women "
        "WHERE match_id IN ("+ids+") AND (striker="+p+" OR bowler="+p+") "
        "ORDER BY match_id, innings, over_no, delivery_in_over LIMIT 1000"
    )
    ball_result=query(ball_sql)
    balls=[dict(zip(ball_result.get("columns") or [],row)) for row in ball_result.get("rows") or []]
    by_match={}
    for meta in matches:
        by_match[str(meta.get("match_id"))]={
            **meta,
            "bat_runs":0,"bat_balls":0,"fours":0,"sixes":0,
            "legal_balls":0,"bowl_runs":0,"wickets":0,
            "_over_runs":{},"_over_legal":{},"_dismissal":"Not out",
        }
    credited={"bowled","caught","caught and bowled","lbw","stumped","hit wicket"}
    for ball in balls:
        mid=str(ball.get("match_id") or "")
        row=by_match.get(mid)
        if row is None:
            continue
        striker=str(ball.get("striker") or "")
        bowler=str(ball.get("bowler") or "")
        bat_runs=int(ball.get("runs_off_bat") or 0)
        extras=int(ball.get("extras") or 0)
        wides=int(ball.get("wides") or 0)
        noballs=int(ball.get("noballs") or 0)
        byes=int(ball.get("byes") or 0)
        legbyes=int(ball.get("legbyes") or 0)
        non_boundary=bool(ball.get("non_boundary"))
        innings=str(ball.get("innings") or "")
        over_no=str(ball.get("over_no") or "")
        over_key=(innings,over_no)
        if striker==name:
            row["bat_runs"]+=bat_runs
            if wides==0:
                row["bat_balls"]+=1
            if not non_boundary and bat_runs==4:
                row["fours"]+=1
            elif not non_boundary and bat_runs==6:
                row["sixes"]+=1
            if str(ball.get("player_out") or "")==name:
                row["_dismissal"]=str(ball.get("wicket_type") or ball.get("other_wicket_type") or "Out")
        if bowler==name:
            conceded=max(0,bat_runs+extras-byes-legbyes)
            row["bowl_runs"]+=conceded
            legal=(wides==0 and noballs==0)
            if legal:
                row["legal_balls"]+=1
                row["_over_legal"][over_key]=row["_over_legal"].get(over_key,0)+1
            row["_over_runs"][over_key]=row["_over_runs"].get(over_key,0)+conceded
            for wicket_type in (ball.get("wicket_type"),ball.get("other_wicket_type")):
                if str(wicket_type or "").casefold() in credited:
                    row["wickets"]+=1
    output=[]
    for row in by_match.values():
        maidens=sum(1 for key,count in row["_over_legal"].items() if count==6 and row["_over_runs"].get(key,0)==0)
        row["maidens"]=maidens
        row["dismissal"]=row.pop("_dismissal")
        row.pop("_over_runs",None); row.pop("_over_legal",None)
        output.append(row)
    return sorted(output,key=lambda item:str(item.get("date") or ""),reverse=True)

def convert(row,team):
    t1,t2=str(row.get("team1") or ""),str(row.get("team2") or "")
    opp=t2 if norm(t1)==norm(team) else t1 if norm(t2)==norm(team) else ""
    if not opp: return None
    winner=str(row.get("winner") or "")
    result="Won" if norm(winner)==norm(team) else "Lost" if winner else "No result"
    runs=int(row.get("bat_runs") or 0); balls=int(row.get("bat_balls") or 0)
    br=int(row.get("bowl_runs") or 0); legal=int(row.get("legal_balls") or 0); wk=int(row.get("wickets") or 0)
    batting={"runs":runs,"balls":balls,"fours":int(row.get("fours") or 0),"sixes":int(row.get("sixes") or 0),"dismissal":str(row.get("dismissal") or "Not out")} if balls or runs else {"status":"did_not_bat"}
    bowling={"overs":f"{legal//6}.{legal%6}","maidens":int(row.get("maidens") or 0),"runs":br,"wickets":wk,"economy":round(br/(legal/6),2) if legal else None} if legal or wk or br else {"status":"did_not_bowl"}
    return {"date":str(row.get("date") or "")[:10],"opponent":opp,"competition":str(row.get("competition") or "ODI international"),"venue":str(row.get("venue") or ""),"format":"ODI","gender":"female","source":SOURCE,"match_id":str(row.get("match_id") or ""),"batting":batting,"bowling":bowling,"result":result}
def merge(old,new):
    records={}
    for r in old or []:
        k=(str(r.get("date") or ""),norm(r.get("opponent")))
        if k!=("",""): records[k]=r
    for r in new:
        k=(str(r.get("date") or ""),norm(r.get("opponent")))
        if k==("",""): continue
        if k not in records: records[k]=r
        else:
            for field in ("competition","venue","format","source","match_id","result"):
                if not records[k].get(field) and r.get(field): records[k][field]=r[field]
            for field in ("batting","bowling"):
                if not records[k].get(field) and r.get(field): records[k][field]=r[field]
    return sorted(records.values(),key=lambda x:str(x.get("date") or ""),reverse=True)[:10]
def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    try:
        from scripts.xi_validation import validate_official_xi
    except ImportError:
        from xi_validation import validate_official_xi
    xi_verified, xi_reason = validate_official_xi(data)
    if not xi_verified:
        print("TigZig player-history collection deferred until first-party official XI verification: " + xi_reason)
        return 0
    target=data.get("target_match") or {}
    if str(target.get("format") or "").upper() not in {"ODI","WODI"} or "women" not in str(target.get("team_1") or "").casefold():
        print("TigZig collector supports Women's ODI only; skipped."); return 0
    date=str(target.get("date") or "")
    if not date: raise SystemExit("Target date missing.")
    bc=[]; mc=[]  # The collector uses a bounded, two-query pattern instead of wide aggregate SQL.
    tasks=[]
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]) or []:
            old=player.get("recent_matches") or []
            keys={(str(x.get("date") or ""),norm(x.get("opponent"))) for x in old}; keys.discard(("",""))
            if player.get("name") and len(keys)<int(player.get("history_required_records",10)):
                tasks.append((str(player.get("cricsheet_canonical_name") or player["name"]),str(team.get("name") or ""),player))
    added=0
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(player_query,n,bc,mc,date):(n,t,p) for n,t,p in tasks}
        for future in as_completed(futures):
            n,t,p=futures[future]
            display_name=str(p.get("name") or n)
            try:
                fresh=[x for row in future.result() if (x:=convert(row,t))]
                p["recent_matches"]=merge(p.get("recent_matches") or [],fresh)
                count=len({(str(x.get("date") or ""),norm(x.get("opponent"))) for x in p["recent_matches"]})
                print(f"{display_name}: {count}/10 sourced records after TigZig; retrieved {len(fresh)}.")
                added+=len(fresh)
            except Exception as e: print(f"TigZig collector issue for {display_name}: {e}",file=sys.stderr)
    data["tigzig_odi_checked_at"]=datetime.now(timezone.utc).isoformat(); data["tigzig_odi_version"]=1; data["tigzig_odi_records_added"]=added
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"TigZig ODI collection complete; incoming sourced records processed: {added}.")
    return 0
if __name__=="__main__":
    try: sys.exit(main())
    except Exception as e: print("TigZig collector failed safely: "+str(e),file=sys.stderr); sys.exit(1)
