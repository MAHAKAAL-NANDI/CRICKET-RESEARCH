#!/usr/bin/env python3
"""Poll Cricbuzz v1 match-centre data; never invent XI announcement timestamps."""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    from scripts.player_name_aliases import canonical_player_name
except ImportError:  # Support direct execution from the scripts directory.
    from player_name_aliases import canonical_player_name

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://www.cricbuzz.com/api/mcenter/v1"
UA="Mozilla/5.0 (compatible; NandiCricketResearch/1.0)"

class PlayingXIHTMLParser(__import__("html.parser", fromlist=["HTMLParser"]).HTMLParser):
    """Read only player-profile links inside Cricbuzz's explicit Playing XI section."""
    def __init__(self):
        super().__init__()
        self.in_heading=False
        self.heading=[]
        self.in_playing_xi=False
        self.in_profile=False
        self.profile=[]
        self.names=[]

    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag in ("h1","h2","h3","h4"):
            self.in_heading=True
            self.heading=[]
        elif tag=="a" and self.in_playing_xi and "/profiles/" in str(attrs.get("href") or ""):
            self.in_profile=True
            self.profile=[]

    def handle_data(self, data):
        if self.in_heading:
            self.heading.append(data)
        if self.in_profile:
            self.profile.append(data)

    def handle_endtag(self, tag):
        if tag in ("h1","h2","h3","h4") and self.in_heading:
            heading=" ".join(" ".join(self.heading).casefold().split())
            if heading=="playing xi":
                self.in_playing_xi=True
            elif heading in {"bench","support staff","supporting staff"}:
                self.in_playing_xi=False
            self.in_heading=False
        elif tag=="a" and self.in_profile:
            parts=[" ".join(x.split()) for x in self.profile if x.strip()]
            if parts:
                self.names.append(parts[0])
            self.in_profile=False
            self.profile=[]

def scorecard_xis(page, data, expected):
    parser=PlayingXIHTMLParser()
    parser.feed(page)
    candidates=parser.names
    rosters={
        str(team.get("name") or ""): [str(p.get("name") or "") for p in team.get("players",[]) if p.get("name")]
        for team in (data.get("teams") or [])
    }
    selected={}
    for team in expected:
        roster={canonical_player_name(name):name for name in rosters.get(team,[])}
        found=[]
        for candidate in candidates:
            clean=re.sub(r"\s*\([^)]*\)","",candidate).strip()
            key=canonical_player_name(clean)
            if key in roster and roster[key] not in found:
                found.append(roster[key])
        if len(found)!=11:
            return {}, f"{team}: found {len(found)}/11 roster-matched players in explicit Playing XI section"
        selected[team]=found
    if len({norm(n) for team in expected for n in selected[team]})!=22:
        return {}, "Playing XI contains duplicate names across teams"
    return selected, ""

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

def set_confirmed_output(value):
    output_path=os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path,"a",encoding="utf-8") as output:
            output.write("confirmed="+("true" if value else "false")+"\n")

def store_unverified_candidate(data, selected, source_url, target_match_key, retrieval_provider):
    """Persist third-party XI observations without promoting them to official XI."""
    observed=datetime.now(timezone.utc).isoformat()
    data["official_playing_xi_candidate"]={
        "status":"candidate_unverified",
        "target_match_key":target_match_key,
        "source":source_url,
        "announced_at":None,
        "observed_at":observed,
        "teams":selected,
        "retrieval_provider":retrieval_provider,
        "note":"Third-party Cricbuzz Playing XI observation; not accepted as first-party official confirmation."
    }
    data["official_playing_xi"]={
        "status":"unconfirmed",
        "target_match_key":target_match_key,
        "source":None,
        "announced_at":None,
        "teams":{},
        "note":"Waiting for an approved first-party board, ICC, or official-team XI source."
    }
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    set_confirmed_output(False)

def main():
    set_confirmed_output(False)
    data=json.loads(DATA.read_text(encoding="utf-8"))
    try:
        from xi_validation import validate_official_xi
        prior_ok,_=validate_official_xi(data)
    except Exception:
        prior_ok=False
    if prior_ok:
        set_confirmed_output(True)
        print("Retaining the already verified first-party XI for this exact fixture.")
        return 0
    match=data.get("target_match") or {}
    expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
    key="|".join(expected+[str(match.get("date") or "")])
    # Never carry an XI record across fixtures. Clear stale names/provenance
    # before any early return (including a missing Cricbuzz match ID).
    prior_xi=data.get("official_playing_xi") or {}
    if prior_xi.get("target_match_key") != key:
        data["official_playing_xi"]={
            "status":"unconfirmed","target_match_key":key,"source":None,
            "announced_at":None,"teams":{},
            "retrieval_provider":"Awaiting independently verified official XI",
            "note":"Previous fixture XI discarded because its fixture key did not match the active target."
        }
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        print("Discarded stale official-XI data from a different fixture.")
    match_id=str(match.get("cricbuzz_match_id") or os.getenv("CRICBUZZ_MATCH_ID","")).strip()
    if not re.fullmatch(r"\d{4,}",match_id):
        print("No Cricbuzz match ID for this fixture; retaining full published squads.")
        return 0

    # Prefer the rendered match-centre page's explicit Playing XI panel. This
    # avoids depending on undocumented match-centre JSON shape/category labels.
    scorecard_url=str(match.get("cricbuzz_match_url") or f"https://www.cricbuzz.com/cricket-match-squads/{match_id}/")
    try:
        request=urllib.request.Request(scorecard_url,headers={"User-Agent":UA,"Accept":"text/html,application/xhtml+xml"})
        with urllib.request.urlopen(request,timeout=25) as response:
            if response.status!=200: raise RuntimeError("HTTP "+str(response.status))
            page=response.read().decode("utf-8","replace")
        selected,why=scorecard_xis(page,data,expected)
        if selected:
            store_unverified_candidate(
                data, selected, scorecard_url, key,
                "Cricbuzz live match-centre Playing XI panel"
            )
            print("Cricbuzz displayed 11 players per team; stored as an unverified candidate only. Waiting for first-party XI confirmation; published squads remain unchanged.")
            return 0
        print("Cricbuzz page fetched but explicit XI panel was incomplete: "+why+"; trying match-centre JSON.")
    except Exception as exc:
        print("Cricbuzz HTML scorecard poll unavailable: "+str(exc)+"; trying match-centre JSON.")
    teams_url=f"{BASE}/{match_id}/teams"
    info_url=f"{BASE}/{match_id}"
    try:
        info_payload=get_json(info_url)
    except Exception as exc:
        print("Match-info endpoint unavailable ("+info_url+"): "+str(exc)+"; retaining full published squads for preview.")
        return 0
    try:
        teams_payload=get_json(teams_url)
    except Exception as exc:
        # Some match-centre responses expose team objects on the match-info
        # endpoint even when the dedicated /teams route is unavailable.
        print("Dedicated teams endpoint unavailable ("+teams_url+"): "+str(exc)+"; trying team objects from match-info.")
        teams_payload=info_payload
    found=team_objects(teams_payload) or team_objects(info_payload)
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
    source_url=f"https://www.cricbuzz.com/cricket-match-facts/{match_id}/"
    try:
        from xi_validation import validate_official_xi
        prior_ok,_=validate_official_xi(data)
        prior_teams=(data.get("official_playing_xi") or {}).get("teams") or {}
        same_lists=prior_ok and all(
            {norm(n) for n in prior_teams.get(team,[])} == {norm(n) for n in selected.get(team,[])}
            for team in expected
        )
    except Exception:
        prior_ok=False; same_lists=False
    if prior_ok:
        set_confirmed_output(True)
        if same_lists:
            print("Retained previously verified first-party XI; Cricbuzz independently matches it.")
        else:
            print("Cricbuzz candidate differs; retaining the previously verified first-party XI.")
        return 0
    data["official_playing_xi_candidate"]={
        "status":"candidate_unverified","target_match_key":key,"source":source_url,
        "announced_at":announced,"observed_at":datetime.now(timezone.utc).isoformat(),
        "retrieval_provider":"Cricbuzz match-centre v1 teams endpoint","teams":selected,
        "note":"Third-party Cricbuzz XI candidate; not accepted as first-party official confirmation."
    }
    data["official_playing_xi"]={
        "status":"unconfirmed","target_match_key":key,"source":None,"announced_at":None,"teams":{},
        "note":"Waiting for an official Windies Cricket, PCB, or ICC announcement."
    }
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("Cricbuzz XI candidate stored only; official XI remains unconfirmed pending first-party evidence.")
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        print("Playing-XI poll failed safely: "+str(exc),file=sys.stderr)
        sys.exit(0)
