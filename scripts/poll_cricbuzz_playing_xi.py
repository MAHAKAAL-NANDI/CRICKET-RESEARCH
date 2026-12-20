#!/usr/bin/env python3
"""Poll Cricbuzz v1 match-centre data; never invent XI announcement timestamps."""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://www.cricbuzz.com/api/mcenter/v1"
UA="Mozilla/5.0 (compatible; NandiCricketResearch/1.0)"

def get_json(url):
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json,text/plain,*/*"})
    with urllib.request.urlopen(req,timeout=20) as response:
        if response.status!=200: raise RuntimeError("HTTP "+str(response.status)+" for "+url)
        return json.loads(response.read().decode("utf-8"))

def norm(value):
    return re.sub(r"[^a-z0-9]","",str(value or "").casefold())

def walk(obj):
    if isinstance(obj,dict):
        yield obj
        for value in obj.values():
            yield from walk(value)
    elif isinstance(obj,list):
        for value in obj:
            yield from walk(value)

def player_name(value):
    if isinstance(value,str): return value.strip()
    if isinstance(value,dict):
        for key in ("fullName","name","playerName","batName","nickName"):
            if value.get(key): return str(value[key]).strip()
    return ""

def extract_team_xi(team):
    """Cricbuzz teams payload groups player rows under category labels."""
    if not isinstance(team,dict): return []
    candidates=[]
    for node in walk(team):
        category=str(node.get("category") or node.get("type") or node.get("name") or "").casefold()
        if "playing" not in category or not ("xi" in category or "11" in category):
            continue
        for key,value in node.items():
            if isinstance(value,list):
                names=[player_name(item) for item in value]
                names=[name for name in names if name]
                if len(names)==11 and len({norm(name) for name in names})==11:
                    candidates.append(names)
    # Some responses put the category label on each player row instead.
    rows=[]
    for node in walk(team):
        category=str(node.get("category") or node.get("type") or "").casefold()
        if "playing" in category and ("xi" in category or "11" in category):
            name=player_name(node)
            if name: rows.append(name)
    if len(rows)==11 and len({norm(name) for name in rows})==11:
        candidates.append(rows)
    unique={tuple(names) for names in candidates}
    return list(unique)[0] if len(unique)==1 else []

def team_objects(payload):
    if not isinstance(payload,dict): return []
    for node in walk(payload):
        found=[]
        for key in ("team1","team2","teamOne","teamTwo"):
            value=node.get(key)
            if isinstance(value,dict):
                name=value.get("teamName") or value.get("name") or value.get("team")
                if isinstance(name,dict): name=name.get("name")
                if name: found.append((str(name),value))
        if len(found)==2: return found
    return []

def toss_present(payload):
    for node in walk(payload):
        for key,value in node.items():
            k=norm(key)
            if ("toss" in k and value not in (None,"",{},[],False)):
                return True
    return False

def announcement_time(*payloads):
    # Only accept explicit announcement-time fields; response refresh/observation
    # timestamps are not the same thing and must never be relabelled.
    keys={"xiannouncedat","playingxiannouncedat","lineupannouncedat","announcedat"}
    for payload in payloads:
        for node in walk(payload):
            for key,value in node.items():
                if norm(key) in keys and value not in (None,""):
                    try:
                        if isinstance(value,(int,float)):
                            return datetime.fromtimestamp(value/1000 if value>10**12 else value,tz=timezone.utc).isoformat()
                        stamp=datetime.fromisoformat(str(value).replace("Z","+00:00"))
                        if stamp.tzinfo is not None: return stamp.astimezone(timezone.utc).isoformat()
                    except (ValueError,OverflowError,OSError):
                        pass
    return None

def apply_confirmed_xi(data, expected, selected, source, announced):
    """Replace active squad lists with the confirmed XI while retaining a raw squad audit snapshot."""
    key="|".join(expected+[str((data.get("target_match") or {}).get("date") or "")])
    squad=data.get("squad_source") or {}
    current=data.get("teams") or []
    if squad.get("fixture_key")==key and squad.get("status") in ("published_squad","published_match_squads"):
        data["published_squad_snapshot"]={
            "target_match_key":key,
            "source":squad.get("source"),
            "checked_at":squad.get("checked_at"),
            "teams":[
                {"name":str(team.get("name") or ""),
                 "players":[str(p.get("name") or "").strip() for p in team.get("players",[]) if str(p.get("name") or "").strip()]}
                for team in current
            ]
        }
    by_team={norm(team.get("name")):team for team in current if isinstance(team,dict)}
    active=[]
    for team_name in expected:
        old=by_team.get(norm(team_name),{})
        by_player={norm(p.get("name")):p for p in old.get("players",[]) if isinstance(p,dict)}
        players=[]
        for name in selected[team_name]:
            player=dict(by_player.get(norm(name),{}))
            player["name"]=name
            player.setdefault("role","Unspecified")
            player.setdefault("recent_matches",[])
            player.setdefault("history_required_records",10)
            player["xi_source"]=source
            player["xi_announced_at"]=announced
            players.append(player)
        team=dict(old)
        team["name"]=team_name
        team["players"]=players
        team["official_xi_source"]=source
        team["official_xi_announced_at"]=announced
        active.append(team)
    data["teams"]=active


def set_confirmed_output(value):
    output_path=os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path,"a",encoding="utf-8") as output:
            output.write("confirmed="+("true" if value else "false")+"\n")

def main():
    set_confirmed_output(False)
    data=json.loads(DATA.read_text(encoding="utf-8"))
    match=data.get("target_match") or {}
    match_id=str(match.get("cricbuzz_match_id") or os.getenv("CRICBUZZ_MATCH_ID","")).strip()
    if not re.fullmatch(r"\d{4,}",match_id):
        # The target fixture URL is authoritative fixture metadata; extract its
        # numeric Cricbuzz match ID when a separate ID field is absent.
        match_url=str(match.get("cricbuzz_match_url") or "")
        url_match=re.search(r"/live-cricket-scores/(\d{4,})/",match_url)
        if url_match:
            match_id=url_match.group(1)
    if not re.fullmatch(r"\d{4,}",match_id):
        print("No Cricbuzz match ID for this fixture; retaining full published squads.")
        return 0
    expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
    key="|".join(expected+[str(match.get("date") or "")])
    teams_url=f"{BASE}/{match_id}/teams"
    info_url=f"{BASE}/{match_id}"
    try:
        teams_payload=get_json(teams_url)
        info_payload=get_json(info_url)
    except Exception as exc:
        print("Match-centre unavailable ("+str(exc)+"); retaining full published squads for preview.")
        return 0
    found=team_objects(teams_payload)
    if not found:
        print("Match-centre response has no recognized two-team structure; retaining full squads.")
        return 0
    selected={}
    for expected_team in expected:
        hits=[extract_team_xi(obj) for name,obj in found if norm(name)==norm(expected_team)]
        hits=[names for names in hits if len(names)==11]
        if len(hits)!=1:
            print("No unambiguous exact playing XI for "+expected_team+"; retaining full squads.")
            return 0
        selected[expected_team]=hits[0]
    if not toss_present(info_payload) and not toss_present(teams_payload):
        print("No toss evidence in match-centre response; retaining full published squads.")
        return 0
    announced=announcement_time(teams_payload,info_payload)
    if not announced:
        # Keep a previously verified XI if the provider later omits its
        # announcement timestamp and the observed names have not changed.
        try:
            from xi_validation import validate_official_xi
            prior_ok,_=validate_official_xi(data)
            prior_teams=(data.get("official_playing_xi") or {}).get("teams") or {}
            same_lists=prior_ok and all(
                {norm(n) for n in prior_teams.get(team,[])} == {norm(n) for n in selected.get(team,[])}
                for team in expected
            )
        except Exception:
            same_lists=False
        if same_lists:
            set_confirmed_output(True)
            print("Retained previously verified official XI; current poll omitted its announcement timestamp.")
            return 0
        data["official_playing_xi"]={
            "status":"pending","target_match_key":key,
            "source":f"https://www.cricbuzz.com/cricket-match-facts/{match_id}/",
            "teams":selected,"retrieval_provider":"Cricbuzz match-centre v1 teams endpoint",
            "observed_at":datetime.now(timezone.utc).isoformat(),
            "note":"XI list observed after toss, but source did not expose an announcement timestamp; not promoted to verified final XI."
        }
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        print("XI names observed, but announcement time is absent; keeping final-XI gate closed.")
        return 0
    source=f"https://www.cricbuzz.com/cricket-match-facts/{match_id}/"
    from xi_validation import valid_source_url
    if not valid_source_url(source):
        print("Cricbuzz is a secondary cross-check, not a first-party XI authority; official-XI confirmation remains blocked.")
        return 0
    apply_confirmed_xi(data,expected,selected,source,announced)
    data["official_playing_xi"]={
        "status":"confirmed","target_match_key":key,
        "source":source,
        "announced_at":announced,"observed_at":datetime.now(timezone.utc).isoformat(),
        "retrieval_provider":"Cricbuzz match-centre v1 teams endpoint",
        "teams":selected
    }
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    set_confirmed_output(True)
    print("Saved exact 11-player lists with source announcement timestamp.")
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        print("Playing-XI poll failed safely: "+str(exc),file=sys.stderr)
        sys.exit(0)
