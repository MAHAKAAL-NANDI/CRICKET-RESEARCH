#!/usr/bin/env python3
"""Supplement T20 player histories from Cricket Australia's official scorecards (no key)."""
import json,re,urllib.parse,urllib.request
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone,timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data/research.json"
BASE="https://apiv2.cricket.com.au/web"

def norm(v):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",str(v or "").casefold()).split())

def name(v):
    if isinstance(v,dict): return str(v.get("displayName") or v.get("name") or v.get("fullName") or "")
    return str(v or "")

def get(path,params=None):
    q=dict(params or {}); q.update({"jsconfig":"eccn:true","format":"json"})
    url=BASE+path+"?"+urllib.parse.urlencode(q)
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; NandiCricketResearch/1.0)","Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=40) as r: data=json.loads(r.read().decode("utf-8"))
    if not isinstance(data,dict) or data.get("responseError"): raise RuntimeError("Cricket Australia API error: "+str(data.get("responseError") if isinstance(data,dict) else data)[:250])
    return data,url

def competitions(payload):
    rows=list(payload.get("competitions") or [])
    for tour in payload.get("tours") or []: rows.extend(tour.get("competitions") or [])
    found={}
    for row in rows:
        cid=row.get("id") or row.get("competitionId"); label=row.get("name") or row.get("competitionName") or ""
        if cid and re.search(r"big bash|\bBBL\b",str(label),re.I): found[str(cid)]={"id":cid,"name":str(label)}
    return list(found.values())

def date_of(f): return str(f.get("startDateTime") or f.get("startDate") or "")[:10]

def merged_row(row,key):
    row=dict(row or {}); nested=row.get(key)
    if isinstance(nested,dict): row={**nested,**row}
    return row

def first(row,keys):
    for k in keys:
        if row.get(k) not in (None,""): return row[k]
    return None

def integer(v):
    try: return int(float(str(v).replace(",","")))
    except (TypeError,ValueError): return None

def batting(row, player_names):
    row=dict(row or {}); player=player_names.get(str(row.get("playerId") or ""),"")
    runs=integer(first(row,["runsScored","runs","score"]))
    if not player or runs is None: return None,None
    return player,{"runs":runs,"balls":integer(first(row,["ballsFaced","balls"])),"fours":integer(first(row,["foursScored","fours"])) or 0,"sixes":integer(first(row,["sixesScored","sixes"])) or 0,"strike_rate":first(row,["strikeRate","strike_rate","sr"]),"dismissal":str(first(row,["dismissalText","dismissal","howOut"]) or "")}

def bowling(row, player_names):
    row=dict(row or {}); player=player_names.get(str(row.get("playerId") or ""),"")
    wk=integer(first(row,["wicketsTaken","wickets","wicket"])); runs=integer(first(row,["runsConceded","runs","conceded"]))
    if not player or (wk is None and runs is None): return None,None
    return player,{"overs":str(first(row,["oversBowled","overs","over"]) or ""),"maidens":integer(first(row,["maidensBowled","maidens","medians"])) or 0,"runs":runs or 0,"wickets":wk or 0,"economy":first(row,["economy","economyRate","econ"])}

def parse(f,card,wanted,target_date):
    detail=card.get("fixture") or {}; innings=detail.get("innings") or []
    date=date_of(f); mid=str(f.get("id") or detail.get("id") or "")
    if not date or date>=target_date or not mid or not innings: return {}
    match_fixture={**f,**detail}
    names={}
    for side in ("home","away"):
        tid=match_fixture.get(side+"TeamId"); nm=name(match_fixture.get(side+"Team")) or match_fixture.get(side+"TeamName") or match_fixture.get(side+"TeamShortName")
        if tid is not None and nm: names[str(tid)]=str(nm)
    player_names={str(p.get("id")):str(p.get("displayName") or p.get("name") or "") for p in (card.get("players") or []) if p.get("id") is not None}
    found={}
    # The official players[] roster identifies every match participant. Mark
    # DNB/no-bowling explicitly, then replace either status if the scorecard
    # contains actual figures for that player.
    for roster_player in card.get("players") or []:
        if roster_player.get("isTwelthMan"):
            continue
        roster_name=player_names.get(str(roster_player.get("id") or ""),"")
        roster_key=norm(roster_name)
        if roster_key in wanted:
            found[roster_key]={"batting":{"status":"did_not_bat"},"bowling":{"status":"did_not_bowl"},"team_id":str(roster_player.get("teamId") or "")}
    for inn in innings:
        bt=str(inn.get("battingTeamId") or ""); bw=str(inn.get("bowlingTeamId") or "")
        for raw in inn.get("batsmen") or inn.get("batting") or []:
            p,stats=batting(raw,player_names); k=norm(p)
            if k in wanted and stats:
                e=found.setdefault(k,{"batting":{},"bowling":{},"team_id":bt}); e["team_id"]=bt or e["team_id"]; e["batting"].pop("status",None); e["batting"].update({a:b for a,b in stats.items() if b not in (None,"")})
        for raw in inn.get("bowlers") or inn.get("bowling") or []:
            p,stats=bowling(raw,player_names); k=norm(p)
            if k in wanted and stats:
                e=found.setdefault(k,{"batting":{},"bowling":{},"team_id":bw}); e["team_id"]=e["team_id"] or bw; e["bowling"].pop("status",None); e["bowling"].update({a:b for a,b in stats.items() if b not in (None,"")})
    out={}
    for k,e in found.items():
        other=[tid for tid in names if tid!=str(e.get("team_id") or "")]
        opponent=names.get(other[0],"") if other else ""
        if not opponent: continue
        if not e["batting"]: e["batting"]={"status":"did_not_bat"}
        if not e["bowling"]: e["bowling"]={"status":"did_not_bowl"}
        out[k]={"date":date,"opponent":opponent,"competition":name(match_fixture.get("competition")) or str(match_fixture.get("competitionName") or "Big Bash League"),"venue":name(match_fixture.get("venueName") or match_fixture.get("venue")),"format":"T20","source":BASE+"/views/scorecard?fixtureId="+urllib.parse.quote(mid),"match_id":"ca_fixture_"+mid,"source_name":"Cricket Australia official scorecard","batting":e["batting"],"bowling":e["bowling"]}
    return out

def merge(player,incoming):
    rows=list(player.get("recent_matches") or [])
    for fresh in incoming:
        day=str(fresh.get("date") or ""); opp=norm(fresh.get("opponent"))
        old=next((r for r in rows if str(r.get("date") or "")==day and norm(r.get("opponent"))==opp),None)
        if old is None:
            same=[r for r in rows if str(r.get("date") or "")==day]
            if len(same)==1: old=same[0]
        if old is None:
            fresh["sources"]=[fresh["source"]]; rows.append(fresh); continue
        srcs=old.setdefault("sources",[])
        for src in (old.get("source"),fresh.get("source")):
            if src and src not in srcs: srcs.append(src)
        for field in ("opponent","competition","venue","format","source","match_id","source_name"):
            if not old.get(field) and fresh.get(field): old[field]=fresh[field]
        for field in ("batting","bowling"):
            current,new=old.get(field) or {},fresh.get(field) or {}
            if current.get("status") and new and not new.get("status"): old[field]=dict(new)
            else:
                current=dict(current)
                for stat,value in new.items():
                    if value not in (None,"") and current.get(stat) in (None,""): current[stat]=value
                old[field]=current
    unique={}
    for row in rows:
        key=(str(row.get("date") or ""),norm(row.get("opponent")),str(row.get("match_id") or ""))
        unique.setdefault(key,row)
    player["recent_matches"]=sorted(unique.values(),key=lambda r:str(r.get("date") or ""),reverse=True)[:10]

def annotate_coverage(data, checked_at):
    checked_sources=[]
    if data.get("cricsheet_history_version") is not None:
        checked_sources.append("Cricsheet T20 archive")
    if data.get("cricket_australia_player_history_version") is not None:
        checked_sources.append("Cricket Australia official scorecards")
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]):
            rows=player.get("recent_matches") or []
            verified=[]
            for row in rows:
                sources=list(row.get("sources") or [])
                if row.get("source"): sources.append(row.get("source"))
                sourced=bool(row.get("match_id")) and any(str(src).startswith("https://") for src in sources)
                batting=row.get("batting"); bowling=row.get("bowling")
                if sourced and isinstance(batting,dict) and batting and isinstance(bowling,dict) and bowling:
                    verified.append(row)
            count=min(10,len(verified))
            player["history_target_records"]=10
            player["history_required_records"]=10
            player["history_verified_records"]=count
            player["history_status"]=("complete_last_10" if count==10 else "partial_verified_history" if count else "no_verified_records_in_checked_sources")
            player["history_checked_at"]=checked_at
            player["history_sources_checked"]=list(checked_sources)


def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    try:
        from scripts.xi_validation import validate_official_xi
    except ImportError:
        from xi_validation import validate_official_xi
    xi_verified, xi_reason = validate_official_xi(data)
    if not xi_verified:
        print("Cricket Australia player-history collection deferred until first-party official XI verification: " + xi_reason)
        return 0
    target=data.get("target_match") or {}; target_date=str(target.get("date") or "")
    if str(target.get("format") or "").upper() in {"ODI","WODI"} and "women" in str(target.get("team_1") or "").casefold():
        checked=datetime.now(timezone.utc).isoformat()
        data["cricket_australia_player_history_checked_at"]=checked
        data["cricket_australia_player_history_version"]=2
        data["cricket_australia_player_history_target_key"]="|".join([str(target.get("team_1") or ""),str(target.get("team_2") or ""),target_date])
        data["cricket_australia_player_history_status"]="skipped_unsupported_format"
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        print("Cricket Australia adapter covers men's Big Bash T20 only; skipped for Women's ODI without reducing history targets.")
        return 0
    if not target_date: raise SystemExit("Target fixture date missing.")
    target_key="|".join([str(target.get("team_1") or ""),str(target.get("team_2") or ""),target_date])
    last_key=str(data.get("cricket_australia_player_history_target_key") or "")
    last_check=data.get("cricket_australia_player_history_checked_at")
    history_gaps=any(
        sum(1 for row in (p.get("recent_matches") or [])[:10]
            if p.get("name") and row.get("match_id")
            and any(str(src).startswith("https://") for src in (list(row.get("sources") or [])+[row.get("source")]))
            and isinstance(row.get("batting"),dict) and row.get("batting")
            and isinstance(row.get("bowling"),dict) and row.get("bowling")) < 10
        for team in data.get("teams",[])[:2] for p in team.get("players",[])
    )
    if data.get("cricket_australia_player_history_version")==2 and last_key==target_key and last_check:
        try:
            checked=datetime.fromisoformat(str(last_check).replace("Z","+00:00"))
            if checked.tzinfo is None: checked=checked.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc)-checked < timedelta(hours=6):
                annotate_coverage(data,last_check)
                DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
                print("Cricket Australia player scorecards are complete; six-hour retry cooldown applies.")
                return 0
        except ValueError:
            pass
    wanted={}; players={}
    for team in data.get("teams",[])[:2]:
        for p in team.get("players",[]):
            if p.get("name"): wanted[norm(p["name"])]=p["name"]; players[norm(p["name"])]=p
    if not wanted: raise SystemExit("No squad players.")
    # Discover current BBL competition IDs from the fixtures feed; use the
    # official Cricket Australia series ID for the prior BBL season.
    feed,feed_url=get("/fixtures",{"year":int(target_date[:4]),"isCompleted":"true","limit":500})
    current_ids=set()
    for f in feed.get("fixtures") or []:
        tour=str((f.get("tour") or {}).get("name") or "")
        game=str(f.get("gameType") or "").casefold()
        if "t20 domestic" in game and "women" not in tour.casefold() and "hundred" not in tour.casefold() and f.get("competitionId"):
            current_ids.add(str(f["competitionId"]))
    historic_ids={2026:["3185"],2027:["4691"]}
    comp_ids=sorted(current_ids | set(historic_ids.get(int(target_date[:4]),[])))
    if not comp_ids: raise SystemExit("Cricket Australia fixtures feed did not expose a men's Big Bash competition ID.")
    fixtures={}
    for comp_id in comp_ids:
        payload,_=get("/fixtures",{"competitionId":comp_id,"isCompleted":"true","limit":500})
        for f in payload.get("fixtures") or []:
            fid=str(f.get("id") or ""); day=date_of(f)
            tour=str((f.get("tour") or {}).get("name") or "")
            fmt=str(f.get("gameType") or "")
            if fid and day and day<target_date and "women" not in tour.casefold() and "hundred" not in tour.casefold() and "t20" in fmt.casefold():
                fixtures[fid]=f
    if not fixtures: raise SystemExit("No completed men's Big Bash scorecards before target date.")
    found={k:[] for k in wanted}; failures=[]
    def fetch(f): return f,get("/views/scorecard",{"fixtureId":f.get("id")})[0]
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs={pool.submit(fetch,f):f for f in fixtures.values()}
        for future in as_completed(jobs):
            try:
                f,card=future.result()
                for k,row in parse(f,card,wanted,target_date).items(): found[k].append(row)
            except Exception as exc: failures.append(str(jobs[future].get("id"))+": "+str(exc)[:150])
    counts={}
    for k,p in players.items():
        merge(p,sorted(found[k],key=lambda r:r.get("date") or "",reverse=True))
        counts[p["name"]]=sum(1 for r in p.get("recent_matches",[]) if r.get("source_name")=="Cricket Australia official scorecard" or any("apiv2.cricket.com.au" in s for s in r.get("sources",[])))
    checked=datetime.now(timezone.utc).isoformat()
    data["cricket_australia_player_history_checked_at"]=checked; data["cricket_australia_player_history_version"]=2; data["cricket_australia_player_history_target_key"]=target_key
    annotate_coverage(data,checked)
    data.setdefault("sections_refresh_source",{})["player_history"]={"primary":"Cricsheet match archives","supplement":"Cricket Australia official match-centre scorecards","checked_at":checked,"competition_ids":comp_ids,"fixtures_feed_source":feed_url,"tours_source":None,"scorecard_source":BASE+"/views/scorecard?fixtureId={fixtureId}","fixtures_checked":len(fixtures),"scorecards_failed":len(failures),"provider_version":2}
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    for n,count in counts.items(): print(str(n)+": "+str(count)+" Cricket Australia records in retained history.")
    print("Cricket Australia scorecards checked: "+str(len(fixtures))+"; failures: "+str(len(failures))+".")
    if failures: print("First failures: "+" | ".join(failures[:5]))
    if not any(counts.values()): raise SystemExit("No exact-name players found in Cricket Australia scorecards; no source improvement verified.")
    return 0

if __name__=="__main__": raise SystemExit(main())
