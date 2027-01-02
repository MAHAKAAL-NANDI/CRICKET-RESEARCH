#!/usr/bin/env python3
"""Supplement T20 player histories from Cricket Australia's official scorecards (no key)."""
import json,re,urllib.parse,urllib.request
try:
    from scripts.player_name_aliases import canonical_player_name
except ImportError:
    from player_name_aliases import canonical_player_name
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone,timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data/research.json"
BASE="https://apiv2.cricket.com.au/web"
# Official BBL fixture API IDs retained when the public catalogue omits completed series.
KNOWN_MENS_T20_COMPETITIONS={
    "2407":"KFC Big Bash League 2023-24 (BBL|13)",
    "2673":"KFC Big Bash League 2024-25 (BBL|14)",
    "3185":"Big Bash League 2025-26 (BBL|15)",
    "4691":"KFC Big Bash League 2026-27 (BBL|16)",
    "4708":"Study NT Top End T20 Series 2026",
}
# Official Cricket Australia historical domestic competition IDs. The live
# catalogue omits completed seasons, so these must be queried explicitly to
# recover players' latest senior List A and first-class matches.
KNOWN_MENS_MULTI_FORMAT_COMPETITIONS={
    "2688":"Sheffield Shield 2024-25",
    "3196":"Sheffield Shield 2025-26",
    "2686":"One-Day Cup 2024-25",
    "3194":"One-Day Cup 2025-26",
    "4688":"One-Day Cup 2026-27",
    "4689":"Sheffield Shield 2026-27",
}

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

def is_supported_mens_t20_competition(label):
    """Compatibility filter: reject women's and Hundred competitions."""
    value=str(label or "").strip()
    return bool(value) and not re.search(r"women|woman|female|wbb(l)?|hundred",value,re.I)


def canonical_match_format(value):
    """Normalize only explicit match formats; preserve FC and List A separately."""
    if isinstance(value, dict):
        value = first(value, ["name", "displayName", "associatedMatchType", "seriesFormatName"])
    raw = re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()
    if not raw or "hundred" in raw:
        return ""
    if re.search(r"\b(t20i|twenty20 international|international t20)\b", raw):
        return "T20I"
    if re.search(r"\bit20\b", raw):
        return "IT20"
    if re.search(r"\b(first class|sheffield shield|fc)\b", raw):
        return "FC"
    if re.search(r"\b(list a|one day cup)\b", raw):
        return "LIST A"
    if re.search(r"\b(odi|one day international)\b", raw):
        return "ODI"
    if re.search(r"\b(t20|twenty20)\b", raw):
        return "T20"
    if re.search(r"\btest\b", raw):
        return "TEST"
    return ""


def source_format_label(value):
    if isinstance(value, dict):
        value = first(value, ["name", "displayName", "associatedMatchType", "seriesFormatName"])
    return str(value or "").strip()


def age_group_label(*values):
    joined = " ".join(source_format_label(value) for value in values).casefold()
    return "U19" if re.search(r"\b(?:u\s*19|under\s*19)\b", joined) else ""


def competitions(payload):
    """Read the complete official competition catalogue, retaining men's T20 events."""
    rows=list(payload.get("competitions") or [])
    for tour in payload.get("tours") or []:
        rows.extend(tour.get("competitions") or [])
    found={}
    for row in rows:
        cid=row.get("id") or row.get("competitionId")
        label=row.get("name") or row.get("competitionName") or ""
        game_type=row.get("gameType") or {}
        formats=row.get("formats") or []
        game_type_name = game_type.get("name") if isinstance(game_type, dict) else game_type
        format_names=[str(game_type_name or "")]
        for item in formats:
            if isinstance(item, dict):
                format_names.append(str(item.get("displayName") or item.get("associatedMatchType") or item.get("seriesFormatName") or ""))
            else:
                format_names.append(str(item or ""))
        supported_formats = sorted({canonical_match_format(item) for item in format_names} - {""})
        if (cid and supported_formats and row.get("isWomensCompetition") is not True
                and is_supported_mens_t20_competition(label)):
            found[str(cid)]={"id":cid,"name":str(label),"formats":supported_formats,
                             "startDateTime":row.get("startDateTime"),"endDateTime":row.get("endDateTime")}
    return list(found.values())


def historical_years(target_date, seasons=10):
    """Calendar years to scan, inclusive of target year and bounded by season count."""
    target_year=int(str(target_date)[:4])
    return list(range(target_year, target_year-seasons, -1))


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


def wanted_key(value, wanted):
    """Resolve shared aliases while retaining compatibility with legacy spaced keys."""
    canonical = canonical_player_name(value)
    if canonical in wanted:
        return canonical
    legacy = norm(value)
    return legacy if legacy in wanted else canonical

def player_id(row):
    """Read the documented player identifier variants used across CA scorecard rows."""
    return str(first(dict(row or {}), ["playerId", "batsmanId", "batterId", "bowlerId", "cricketerId"]) or "")


def batting(row, player_names):
    row=dict(row or {}); player=player_names.get(player_id(row),"")
    runs=integer(first(row,["runsScored","runs","score"]))
    if not player or runs is None: return None,None
    return player,{"runs":runs,"balls":integer(first(row,["ballsFaced","balls"])),"fours":integer(first(row,["foursScored","fours"])) or 0,"sixes":integer(first(row,["sixesScored","sixes"])) or 0,"strike_rate":first(row,["strikeRate","strike_rate","sr"]),"dismissal":str(first(row,["dismissalText","dismissal","howOut"]) or "")}

def bowling(row, player_names):
    row=dict(row or {}); player=player_names.get(player_id(row),"")
    wk=integer(first(row,["wicketsTaken","wickets","wicket"])); runs=integer(first(row,["runsConceded","runs","conceded"]))
    if not player or (wk is None and runs is None): return None,None
    return player,{"overs":str(first(row,["oversBowled","overs","over"]) or ""),"maidens":integer(first(row,["maidensBowled","maidens","medians"])) or 0,"runs":runs or 0,"wickets":wk or 0,"economy":first(row,["economy","economyRate","econ"])}

def parse(f,card,wanted,target_date):
    detail=card.get("fixture") or {}
    innings=detail.get("innings") or []
    requested_id=str(f.get("id") or "")
    returned_id=str(first(detail, ["id", "fixtureId", "matchId"]) or "")
    if returned_id and requested_id and returned_id != requested_id:
        return {}
    date=date_of(f) or date_of(detail)
    mid=requested_id or returned_id
    if not date or date>=target_date or not mid or not innings:
        return {}
    match_fixture={**f,**detail}
    raw_format_value=first(detail, ["gameType", "gameTypeName", "format", "matchType"])
    format_source="scorecard" if raw_format_value not in (None, "") else "fixture"
    if raw_format_value in (None, ""):
        raw_format_value=first(f, ["gameType", "gameTypeName", "format", "matchType"])
    raw_format=source_format_label(raw_format_value)
    match_format=canonical_match_format(raw_format_value)
    if not match_format:
        return {}
    age_group=age_group_label(raw_format_value, match_fixture.get("competition"), match_fixture.get("competitionName"))
    names={}
    for side in ("home","away"):
        tid=match_fixture.get(side+"TeamId"); nm=name(match_fixture.get(side+"Team")) or match_fixture.get(side+"TeamName") or match_fixture.get(side+"TeamShortName")
        if tid is not None and nm: names[str(tid)]=str(nm)
    player_names={str(first(p, ["id", "playerId", "cricketerId"])):str(p.get("displayName") or p.get("name") or "") for p in (card.get("players") or []) if first(p, ["id", "playerId", "cricketerId"]) is not None}
    found={}
    # The official players[] roster identifies every match participant. Mark
    # DNB/no-bowling explicitly, then replace either status if the scorecard
    # contains actual figures for that player.
    for roster_player in card.get("players") or []:
        if roster_player.get("isTwelthMan"):
            continue
        roster_name=player_names.get(str(first(roster_player, ["id", "playerId", "cricketerId"]) or ""),"")
        roster_key=wanted_key(roster_name,wanted)
        if roster_key in wanted:
            found[roster_key]={"batting":{"status":"did_not_bat"},"bowling":{"status":"did_not_bowl"},"team_id":str(roster_player.get("teamId") or "")}
    for inn in innings:
        bt=str(inn.get("battingTeamId") or ""); bw=str(inn.get("bowlingTeamId") or "")
        for raw in inn.get("batsmen") or inn.get("batting") or []:
            p,stats=batting(raw,player_names); k=wanted_key(p,wanted)
            if k in wanted and stats:
                e=found.setdefault(k,{"batting":{},"bowling":{},"team_id":bt}); e["team_id"]=bt or e["team_id"]; e["batting"].pop("status",None); e["batting"].update({a:b for a,b in stats.items() if b not in (None,"")})
        for raw in inn.get("bowlers") or inn.get("bowling") or []:
            p,stats=bowling(raw,player_names); k=wanted_key(p,wanted)
            if k in wanted and stats:
                e=found.setdefault(k,{"batting":{},"bowling":{},"team_id":bw}); e["team_id"]=e["team_id"] or bw; e["bowling"].pop("status",None); e["bowling"].update({a:b for a,b in stats.items() if b not in (None,"")})
    out={}
    for k,e in found.items():
        other=[tid for tid in names if tid!=str(e.get("team_id") or "")]
        opponent=names.get(other[0],"") if other else ""
        if not opponent: continue
        if not e["batting"]: e["batting"]={"status":"did_not_bat"}
        if not e["bowling"]: e["bowling"]={"status":"did_not_bowl"}
        out[k]={"date":date,"opponent":opponent,"competition":name(match_fixture.get("competition")) or str(match_fixture.get("competitionName") or "Big Bash League"),"venue":name(match_fixture.get("venueName") or match_fixture.get("venue")),"format":match_format,"source_format_label":raw_format,"format_source":format_source,"age_group":age_group,"gender":"male","source":BASE+"/views/scorecard?fixtureId="+urllib.parse.quote(mid),"match_id":"ca_fixture_"+mid,"source_name":"Cricket Australia official scorecard","batting":e["batting"],"bowling":e["bowling"]}
    return out

def opponent_key(value):
    # Providers inconsistently append gender labels to the same team name.
    # Remove only terminal labels so "Adelaide Strikers" and
    # "Adelaide Strikers Men" resolve to the same opponent.
    parts=norm(value).split()
    while parts and parts[-1] in {"men","mens","women","womens","male","female"}:
        parts.pop()
    return " ".join(parts)


def merge(player,incoming):
    rows=list(player.get("recent_matches") or [])
    for fresh in incoming:
        day=str(fresh.get("date") or ""); opp=opponent_key(fresh.get("opponent"))
        old=next((r for r in rows
                  if str(r.get("date") or "")==day
                  and opponent_key(r.get("opponent"))==opp),None)
        # Match identity must include the opponent. Two different fixtures can
        # occur on the same date; merging them by date alone contaminates the
        # player's scorecard and can falsely satisfy the ten-match history gate.
        if old is None:
            fresh["sources"]=[fresh["source"]]; rows.append(fresh); continue
        srcs=old.setdefault("sources",[])
        for src in (old.get("source"),fresh.get("source")):
            if src and src not in srcs: srcs.append(src)
        for field in ("opponent","competition","venue","format","source_format_label","format_source","age_group","source","match_id","source_name"):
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
        # Preserve distinct formats on the same date against the same opponent.
        # Cricket Australia supplements run after Cricbuzz/ESPN and must never
        # collapse valid T20/T20I appearances merely because venue labels or
        # provider match IDs differ. Format is part of the appearance identity.
        key=(str(row.get("date") or ""),opponent_key(row.get("opponent")),
             str(row.get("format") or "").upper(), str(row.get("age_group") or "").upper())
        unique.setdefault(key,row)
    player["recent_matches"]=sorted(
        unique.values(), key=lambda r: str(r.get("date") or ""), reverse=True
    )[:10]

def annotate_coverage(data, checked_at):
    checked_sources=[]
    if data.get("cricsheet_history_version") is not None:
        checked_sources.append("Cricsheet T20 archive")
    if data.get("cricket_australia_player_history_version") is not None:
        checked_sources.append("Cricket Australia official scorecards")
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]):
            # Normalize cross-provider aliases already retained from earlier runs
            # before calculating verified appearance counts.
            merge(player, [])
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
            # Preserve an independently audited short-career conclusion when
            # this supplemental collector retains fewer than ten rows. The
            # final readiness validator re-checks all counts, evidence URLs,
            # hosts, timestamps and source fields; this label alone cannot pass it.
            existing_status=player.get("history_status")
            if count==10:
                player["history_status"]="complete_last_10"
            elif count>0 and existing_status=="complete_career_under_10":
                player["history_status"]=existing_status
            elif count==0 and existing_status=="no_prior_appearances_confirmed":
                player["history_status"]=existing_status
            else:
                player["history_status"]="partial_verified_history" if count else "no_verified_records_in_checked_sources"
            player["history_checked_at"]=checked_at
            player["history_sources_checked"]=list(checked_sources)


def history_coverage_satisfied(player):
    """Return true only for ten sourced appearances or an audited short career."""
    if player.get("history_status") == "complete_career_under_10":
        coverage=player.get("history_career_coverage") or {}
        if coverage.get("coverage_complete") is True:
            return True
    if player.get("history_status") == "no_prior_appearances_confirmed":
        if player.get("history_no_appearances_evidence"):
            return True
    verified=0
    for row in (player.get("recent_matches") or [])[:10]:
        sources=list(row.get("sources") or [])
        if row.get("source"): sources.append(row.get("source"))
        if (row.get("match_id") and any(str(src).startswith("https://") for src in sources)
                and isinstance(row.get("batting"),dict) and row.get("batting")
                and isinstance(row.get("bowling"),dict) and row.get("bowling")):
            verified += 1
    return verified >= 10


def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    # Official Cricket Australia scorecards can enrich the full published squad pre-toss.
    target=data.get("target_match") or {}; target_date=str(target.get("date") or "")
    if str(target.get("format") or "").upper() in {"ODI","WODI"} and "women" in str(target.get("team_1") or "").casefold():
        checked=datetime.now(timezone.utc).isoformat()
        data["cricket_australia_player_history_checked_at"]=checked
        data["cricket_australia_player_history_version"]=3
        data["cricket_australia_player_history_target_key"]="|".join([str(target.get("team_1") or ""),str(target.get("team_2") or ""),target_date])
        data["cricket_australia_player_history_status"]="skipped_unsupported_format"
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        print("Cricket Australia adapter supports men's Big Bash/T20 Max T20; skipped for Women's ODI without reducing history targets.")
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
    if data.get("cricket_australia_player_history_version")==3 and last_key==target_key and last_check:
        try:
            checked=datetime.fromisoformat(str(last_check).replace("Z","+00:00"))
            if checked.tzinfo is None: checked=checked.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc)-checked < timedelta(hours=6) and not history_gaps:
                annotate_coverage(data,last_check)
                DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
                print("Cricket Australia player scorecards are complete; six-hour retry cooldown applies.")
                return 0
        except ValueError:
            pass
    wanted={}; players={}
    for team in data.get("teams",[])[:2]:
        for p in team.get("players",[]):
            if p.get("name"):
                key=canonical_player_name(p["name"])
                wanted[key]=p["name"]
                players[key]=p
    if not wanted: raise SystemExit("No squad players.")
    # The /fixtures?year=... parameter is not a reliable historical filter.
    # Scan official men's T20, List A/ODI and first-class competitions so
    # player history means latest ten actual matches across formats.
    catalogue,catalogue_url=get("/competitions",{})
    discovered=competitions(catalogue)
    competition_ids={str(item["id"]):str(item["name"]) for item in discovered}
    competition_ids.update(KNOWN_MENS_T20_COMPETITIONS)
    competition_ids.update(KNOWN_MENS_MULTI_FORMAT_COMPETITIONS)
    comp_ids=sorted(competition_ids)
    if not comp_ids:
        raise SystemExit("Cricket Australia competition catalogue exposed no supported men's Big Bash/T20 Max T20 competitions.")
    fixtures={}
    for comp_id in comp_ids:
        payload,_=get("/fixtures",{"competitionId":comp_id,"isCompleted":"true","limit":500})
        for f in payload.get("fixtures") or []:
            fid=str(f.get("id") or ""); day=date_of(f)
            tour=str((f.get("tour") or {}).get("name") or "")
            label=" ".join([tour,str(f.get("competitionName") or ""),str((f.get("competition") or {}).get("name") or ""),competition_ids.get(comp_id,"")])
            # Missing fixture-list format is not a reason to drop the row:
            # inspect the authoritative scorecard detail before deciding.
            if (fid and day and day<target_date and is_supported_mens_t20_competition(label)
                    and f.get("isWomensMatch") is not True):
                fixtures[fid]=f
    if not fixtures: raise SystemExit("No completed men's T20, List A or first-class scorecards before target date.")
    # Scan newest scorecards first in small concurrent batches. Stop as soon as
    # every squad member has ten independently sourced appearances across formats (or an
    # already-audited short/zero-career conclusion). The old implementation
    # submitted every historical fixture at once, causing avoidable long runs.
    fixtures_ordered=sorted(
        fixtures.values(),
        key=lambda f: (date_of(f), str(f.get("id") or "")),
        reverse=True,
    )
    failures=[]; fixtures_checked=0
    def fetch(f): return f,get("/views/scorecard",{"fixtureId":f.get("id")})[0]
    for offset in range(0,len(fixtures_ordered),4):
        batch=fixtures_ordered[offset:offset+4]
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs={pool.submit(fetch,f):f for f in batch}
            for future in as_completed(jobs):
                fixture=jobs[future]
                try:
                    f,card=future.result()
                    fixtures_checked += 1
                    for k,row in parse(f,card,wanted,target_date).items():
                        merge(players[k],[row])
                except Exception as exc:
                    fixtures_checked += 1
                    failures.append(str(fixture.get("id"))+": "+str(exc)[:150])
        if all(history_coverage_satisfied(player) for player in players.values()):
            print("Stopped Cricket Australia scan early: all published-squad player histories meet their verified coverage target.")
            break
    counts={}
    for k,p in players.items():
        counts[p["name"]]=sum(1 for r in p.get("recent_matches",[]) if r.get("source_name")=="Cricket Australia official scorecard" or any("apiv2.cricket.com.au" in s for s in r.get("sources",[])))
    checked=datetime.now(timezone.utc).isoformat()
    data["cricket_australia_player_history_checked_at"]=checked; data["cricket_australia_player_history_version"]=3; data["cricket_australia_player_history_target_key"]=target_key
    annotate_coverage(data,checked)
    data.setdefault("sections_refresh_source",{})["player_history"]={"primary":"Cricsheet match archives","supplement":"Cricket Australia official match-centre scorecards","checked_at":checked,"competition_ids":comp_ids,"competition_catalogue_source":catalogue_url,"competition_names":competition_ids,"competition_metadata":discovered,"tours_source":None,"scorecard_source":BASE+"/views/scorecard?fixtureId={fixtureId}","fixtures_available":len(fixtures),"fixtures_checked":fixtures_checked,"scorecards_failed":len(failures),"provider_version":2}
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    for n,count in counts.items(): print(str(n)+": "+str(count)+" Cricket Australia records in retained history.")
    print("Cricket Australia men's multi-format scorecards checked: "+str(len(fixtures))+"; failures: "+str(len(failures))+".")
    if failures: print("First failures: "+" | ".join(failures[:5]))
    if not any(counts.values()): raise SystemExit("No exact-name players found in Cricket Australia scorecards; no source improvement verified.")
    return 0

if __name__=="__main__": raise SystemExit(main())
