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
    # Runtime schema discovery avoids hardcoding assumptions about API column aliases.
    bid=pick(["match_id"],bc); striker=pick(["striker","batter"],bc); bowler=pick(["bowler"],bc)
    runs=pick(["runs_off_bat"],bc); extras=pick(["extras"],bc,False); wides=pick(["wides"],bc,False); nb=pick(["noballs","no_balls"],bc,False)
    byes=pick(["byes"],bc,False); lb=pick(["legbyes","leg_byes"],bc,False); wt=pick(["wicket_type"],bc,False); nbnd=pick(["non_boundary"],bc,False)
    mid=pick(["match_id"],mc); dt=pick(["start_date","date"],mc); t1=pick(["team1","team_1"],mc); t2=pick(["team2","team_2"],mc)
    venue=pick(["venue"],mc,False); event=pick(["event","competition","series"],mc,False); winner=pick(["winner"],mc,False)
    mt=pick(["match_type"],mc,False); gender=pick(["gender"],mc,False)
    p=lit(name); bstr=ref("b",striker); bbowl=ref("b",bowler); br=ref("b",runs)
    wide= "COALESCE("+ref("b",wides)+",0)" if wides else "0"
    no_ball="COALESCE("+ref("b",nb)+",0)" if nb else "0"
    ex="COALESCE("+ref("b",extras)+",0)" if extras else "0"
    by="COALESCE("+ref("b",byes)+",0)" if byes else "0"
    leg="COALESCE("+ref("b",lb)+",0)" if lb else "0"
    bound="1" if not nbnd else "CASE WHEN COALESCE(CAST("+ref("b",nbnd)+" AS VARCHAR),'false') IN ('true','1') THEN 0 ELSE 1 END"
    credited=("CASE WHEN "+bbowl+"="+p+" AND LOWER(COALESCE("+ref("b",wt)+",'')) IN ('bowled','caught','caught and bowled','lbw','stumped','hit wicket') THEN 1 ELSE 0 END") if wt else "0"
    filters=[ref("m",dt)+" < "+lit(date)]
    if mt: filters.append("UPPER(COALESCE("+ref("m",mt)+",''))='ODI'")
    if gender: filters.append("LOWER(COALESCE("+ref("m",gender)+",''))='female'")
    sel=[
      ref("m",mid)+" AS match_id",ref("m",dt)+" AS date",ref("m",t1)+" AS team1",ref("m",t2)+" AS team2",
      (ref("m",venue) if venue else "''")+" AS venue",(ref("m",event) if event else "''")+" AS competition",
      (ref("m",winner) if winner else "''")+" AS winner",
      "SUM(CASE WHEN "+bstr+"="+p+" THEN COALESCE("+br+",0) ELSE 0 END) AS bat_runs",
      "SUM(CASE WHEN "+bstr+"="+p+" AND "+wide+"=0 THEN 1 ELSE 0 END) AS bat_balls",
      "SUM(CASE WHEN "+bstr+"="+p+" AND COALESCE("+br+",0)=4 THEN "+bound+" ELSE 0 END) AS fours",
      "SUM(CASE WHEN "+bstr+"="+p+" AND COALESCE("+br+",0)=6 THEN "+bound+" ELSE 0 END) AS sixes",
      "SUM(CASE WHEN "+bbowl+"="+p+" AND "+wide+"=0 AND "+no_ball+"=0 THEN 1 ELSE 0 END) AS legal_balls",
      "SUM(CASE WHEN "+bbowl+"="+p+" THEN COALESCE("+br+",0)+"+ex+"-"+by+"-"+leg+" ELSE 0 END) AS bowl_runs",
      "SUM("+credited+") AS wickets"]
    group=[ref("m",x) for x in [mid,dt,t1,t2] if x]+[ref("m",x) for x in [venue,event,winner] if x]
    sql="SELECT "+", ".join(sel)+" FROM "+qi("ball_by_ball_odi_women")+" b JOIN "+qi("match_info_odi_women")+" m ON "+ref("b",bid)+"="+ref("m",mid)+" WHERE ("+bstr+"="+p+" OR "+bbowl+"="+p+") AND "+" AND ".join(filters)+" GROUP BY "+", ".join(group)+" ORDER BY date DESC LIMIT 10"
    res=query(sql); return [dict(zip(res.get("columns") or [],row)) for row in res.get("rows") or []]
def convert(row,team):
    t1,t2=str(row.get("team1") or ""),str(row.get("team2") or "")
    opp=t2 if norm(t1)==norm(team) else t1 if norm(t2)==norm(team) else ""
    if not opp: return None
    winner=str(row.get("winner") or "")
    result="Won" if norm(winner)==norm(team) else "Lost" if winner else "No result"
    runs=int(row.get("bat_runs") or 0); balls=int(row.get("bat_balls") or 0)
    br=int(row.get("bowl_runs") or 0); legal=int(row.get("legal_balls") or 0); wk=int(row.get("wickets") or 0)
    batting={"runs":runs,"balls":balls,"fours":int(row.get("fours") or 0),"sixes":int(row.get("sixes") or 0),"dismissal":"Not out"} if balls or runs else {"status":"did_not_bat"}
    bowling={"overs":f"{legal//6}.{legal%6}","maidens":0,"runs":br,"wickets":wk,"economy":round(br/(legal/6),2) if legal else None} if legal or wk or br else {"status":"did_not_bowl"}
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
    data=json.loads(DATA.read_text(encoding="utf-8")); target=data.get("target_match") or {}
    if str(target.get("format") or "").upper() not in {"ODI","WODI"} or "women" not in str(target.get("team_1") or "").casefold():
        print("TigZig collector supports Women's ODI only; skipped."); return 0
    date=str(target.get("date") or "")
    if not date: raise SystemExit("Target date missing.")
    bc=cols("ball_by_ball_odi_women"); mc=cols("match_info_odi_women")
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
