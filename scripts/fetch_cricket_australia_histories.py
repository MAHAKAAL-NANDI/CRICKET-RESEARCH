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
    if not isinstance(data,dict) or data.get("responseError"): raise RuntimeError("Cricket Australia API error: "+str(data.get("responseError") if isinstance(data,dict) else data)[:150])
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
    if str(first(row,["dismissalText","dismissal","howOut"]) or "").casefold().strip() in ("yet to bat","did not bat","dnb"):
        return None,None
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
    if not date or date>=target_date or not mid or str(detail.get("id") or mid)!=mid or not innings: return {}
    match_fixture={**f,**detail}
    names={}
    for side in ("home","away"):
        team=card.get(side+"Team") or match_fixture.get(side+"Team") or {}
        tid=team.get("id") if isinstance(team,dict) else None
        if tid is None: tid=match_fixture.get(side+"TeamId")
        nm=name(team) or match_fixture.get(side+"TeamName") or match_fixture.get(side+"TeamShortName")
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
    # Assign each scorecard player to the side whose batting/bowling list contains them.
    for inn in innings:
        batting_team=str(inn.get("battingTeamId") or "")
        bowling_team=str(inn.get("bowlingTeamId") or "")
        for group, team_id in (("batsmen",batting_team),("bowlers",bowling_team)):
            for raw in inn.get(group) or []:
                player_name=player_names.get(str(raw.get("playerId") or ""),"")
                player_key=norm(player_name)
                if player_key in wanted:
                    entry=found.setdefault(player_key,{"batting":{"status":"did_not_bat"},"bowling":{"status":"did_not_bowl"},"team_id":team_id})
                    if not entry.get("team_id"): entry["team_id"]=team_id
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
        out[k]={"date":date,"opponent":opponent,"competition":name(match_fixture.get("competition")) or str(match_fixture.get("competitionName") or "Big Bash League"),"venue":name(card.get("venue") or match_fixture.get("venueName") or match_fixture.get("venue")),"format":"T20","source":BASE+"/views/scorecard?fixtureId="+urllib.parse.quote(mid),"match_id":"ca_fixture_"+mid,"source_name":"Cricket Australia official scorecard","batting":e["batting"],"bowling":e["bowling"]}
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
    if int(data.get("cricsheet_archives_checked") or 0) > 0:
        checked_sources.append("Cricsheet T20 archive")
    section=(data.get("sections_refresh_source") or {}).get("player_history") or {}
    ca_fixtures=int(data.get("cricket_australia_player_history_fixtures_checked") or section.get("fixtures_checked") or 0)
    if ca_fixtures > 0:
        checked_sources.append("Cricket Australia official scorecards")
    target=data.get("target_match") or {}
    any_records=any(
        bool((player.get("recent_matches") or []))
        for team in data.get("teams",[])[:2] for player in team.get("players",[])
    )
    data["cricket_australia_player_history_any_records"]=any_records
    scope=str(data.get("cricket_australia_player_history_scope") or section.get("scope") or "")
    if not scope and ca_fixtures>0:
        gender="Women's" if "women" in str(target.get("team_1") or "").casefold() else "Men's"
        scope=f"{gender} {str(target.get('format') or 'T20')} official Cricket Australia scorecards for {str(target.get('competition') or 'target competition')}"
    data["cricket_australia_player_history_any_records"]=any_records
    data["cricket_australia_player_history_scope"]=scope
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]):
            records=player.get("recent_matches") or []
            verified=[]
            for record in records:
                source=str(record.get("source_url") or record.get("source") or "")
                record_format=str(record.get("format") or "").upper()
                if (record.get("match_id") and record.get("date")
                        and record_format in ("T20","T20I")
                        and source.startswith(("https://apiv2.cricket.com.au/","https://cricsheet.org/"))
                        and isinstance(record.get("batting"),dict) and record.get("batting")
                        and isinstance(record.get("bowling"),dict) and record.get("bowling")):
                    verified.append(record)
            count=min(10,len(verified))
            required=max(1,count)
            player["history_target_records"]=10
            player["history_required_records"]=required
            player["history_verified_records"]=count
            player["history_status"]=("complete_last_10" if count==10 else "partial_verified_history" if count else "no_verified_records_in_checked_sources")
            player["history_checked_at"]=checked_at
            player["history_sources_checked"]=list(checked_sources)
            player["history_search_complete"]=bool(checked_sources) and any_records and bool(scope)
            player["history_search_scope"]=scope


def main():
    data=json.loads(DATA.read_text(encoding="utf-8")); target=data.get("target_match") or {}; target_date=str(target.get("date") or "")
    if not target_date: raise SystemExit("Target fixture date missing.")
    target_key="|".join([str(target.get("team_1") or ""),str(target.get("team_2") or ""),target_date])
    last_key=str(data.get("cricket_australia_player_history_target_key") or "")
    last_check=data.get("cricket_australia_player_history_checked_at")
    cached_players=[player for team in data.get("teams",[])[:2] for player in team.get("players",[])]
    has_cached_player_records=(
        bool(cached_players)
        and any(bool(player.get("recent_matches")) for player in cached_players)
        and all(player.get("history_search_complete") is True for player in cached_players)
    )
    if data.get("cricket_australia_player_history_version")==5 and last_key==target_key and last_check and has_cached_player_records:
        try:
            checked=datetime.fromisoformat(str(last_check).replace("Z","+00:00"))
            if checked.tzinfo is None: checked=checked.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc)-checked < timedelta(hours=6):
                annotate_coverage(data,last_check)
                DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
                print("Cricket Australia player scorecards are in the six-hour retry window for this fixture.")
                return 0
        except ValueError:
            pass
    wanted={}; players={}
    for team in data.get("teams",[])[:2]:
        for p in team.get("players",[]):
            if p.get("name"): wanted[norm(p["name"])]=p["name"]; players[norm(p["name"])]=p
    if not wanted: raise SystemExit("No squad players.")
    # Discover every BBL season available from the official team fixture feeds.
    target_card,_=get("/views/scorecard",{"fixtureId":target.get("cricket_australia_fixture_id")})
    target_fixture=target_card.get("fixture") or {}
    target_ids=[
        str(target.get("home_team_id") or (target_card.get("homeTeam") or {}).get("id") or target_fixture.get("homeTeamId") or ""),
        str(target.get("away_team_id") or (target_card.get("awayTeam") or {}).get("id") or target_fixture.get("awayTeamId") or ""),
    ]
    if not all(target_ids) or len(set(target_ids))!=2:
        raise SystemExit("Official target fixture has no verified home/away team IDs.")
    comp_ids=set()
    team_feed_urls=[]
    for team_id in target_ids:
        team_feed,team_feed_url=get("/fixtures",{"teamId":team_id,"isCompleted":"true","limit":500})
        team_feed_urls.append(team_feed_url)
        for row in team_feed.get("fixtures") or []:
            tour=str((row.get("tour") or {}).get("name") or "")
            game=str(row.get("gameType") or "").casefold()
            if "big bash" in tour.casefold() and "women" not in tour.casefold() and "t20" in game and row.get("competitionId"):
                comp_ids.add(str(row["competitionId"]))
    if not comp_ids:
        feed,feed_url=get("/fixtures",{"year":int(target_date[:4]),"isCompleted":"true","limit":500})
        for row in feed.get("fixtures") or []:
            tour=str((row.get("tour") or {}).get("name") or "")
            game=str(row.get("gameType") or "").casefold()
            if "big bash" in tour.casefold() and "women" not in tour.casefold() and "t20" in game and row.get("competitionId"):
                comp_ids.add(str(row["competitionId"]))
        team_feed_urls=[feed_url]
    comp_ids=sorted(comp_ids)
    if not comp_ids: raise SystemExit("Cricket Australia team feeds did not expose historical men's Big Bash competition IDs.")
    fixtures={}
    for comp_id in comp_ids:
        payload,_=get("/fixtures",{"competitionId":comp_id,"isCompleted":"true","limit":500})
        for row in payload.get("fixtures") or []:
            fid=str(row.get("id") or ""); day=date_of(row)
            tour=str((row.get("tour") or {}).get("name") or "")
            fmt=str(row.get("gameType") or "")
            if fid and day and day<target_date and row.get("isCompleted") is True and "women" not in tour.casefold() and "big bash" in tour.casefold() and "t20" in fmt.casefold():
                fixtures[fid]=row
    fixtures=dict(sorted(fixtures.items(),key=lambda item:str(item[1].get("startDateTime") or ""),reverse=True)[:120])
    if not fixtures: raise SystemExit("No completed men's Big Bash scorecards before target date.")
    found={k:[] for k in wanted}; failures=[]
    def fetch(f):
        card=get("/views/scorecard",{"fixtureId":f.get("id")})[0]
        detail=card.get("fixture") or {}
        player_ids=set()
        for inning in detail.get("innings") or []:
            for group in ("batsmen","bowlers"):
                for row in inning.get(group) or []:
                    pid=row.get("playerId")
                    if pid is not None:
                        player_ids.add(str(pid))
        # Completed scorecards normally already embed the full participant
        # roster. Only make the extra roster request when that data is absent.
        if player_ids and not card.get("players"):
            roster=get("/players",{"playerIds":",".join(sorted(player_ids))})[0]
            card["players"]=roster.get("players") or []
        return f,card
    with ThreadPoolExecutor(max_workers=6) as pool:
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
    data["cricket_australia_player_history_checked_at"]=checked
    data["cricket_australia_player_history_version"]=5
    data["cricket_australia_player_history_target_key"]=target_key
    data["cricket_australia_player_history_fixtures_checked"]=len(fixtures)
    data["cricket_australia_player_history_any_records"]=bool(any(counts.values()))
    gender_scope="Women's" if "women" in str(target.get("team_1") or "").casefold() else "Men's"
    data["cricket_australia_player_history_scope"]=f"{gender_scope} {str(target.get('format') or 'T20')} official Cricket Australia scorecards for {str(target.get('competition') or 'target competition')}"
    data.setdefault("sections_refresh_source",{})["player_history"]={"primary":"Cricsheet match archives","supplement":"Cricket Australia official match-centre scorecards","checked_at":checked,"competition_ids":comp_ids,"fixtures_feed_source":(team_feed_urls[0] if team_feed_urls else ""), "team_fixtures_feed_sources":team_feed_urls,"tours_source":None,"scorecard_source":BASE+"/views/scorecard?fixtureId={fixtureId}","fixtures_checked":len(fixtures),"scorecards_failed":len(failures),"provider_version":5}
    annotate_coverage(data,checked)
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    for n,count in counts.items(): print(str(n)+": "+str(count)+" Cricket Australia records in retained history.")
    print("Cricket Australia scorecards checked: "+str(len(fixtures))+"; failures: "+str(len(failures))+".")
    if failures: print("First failures: "+" | ".join(failures[:5]))
    if not any(counts.values()): raise SystemExit("No exact-name players found in Cricket Australia scorecards; no source improvement verified.")
    return 0

if __name__=="__main__": raise SystemExit(main())
