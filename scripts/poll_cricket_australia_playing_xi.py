#!/usr/bin/env python3
"""Promote a Cricket Australia XI only when the first-party API supplies exact XI and announcement time."""
import json, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    from .poll_cricbuzz_playing_xi import apply_confirmed_xi
except ImportError:
    from poll_cricbuzz_playing_xi import apply_confirmed_xi
try:
    from .xi_validation import valid_announcement_timestamp, valid_source_url
except ImportError:
    from xi_validation import valid_announcement_timestamp, valid_source_url

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://apiv2.cricket.com.au/web"
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"

def get_json(url):
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=30) as response:
        if response.status!=200: raise RuntimeError("HTTP "+str(response.status))
        data=json.loads(response.read().decode("utf-8"))
    if not isinstance(data,dict) or data.get("responseError"): raise RuntimeError("Invalid Cricket Australia scorecard response.")
    return data

def norm(value):
    return re.sub(r"[^a-z0-9]+","",str(value or "").casefold())

def norm_team(value):
    value=str(value or "").strip()
    if re.search(r"\s+women$",value,flags=re.I): return norm(value)
    return norm(re.sub(r"\s+men$","",value,flags=re.I))

def walk(obj):
    if isinstance(obj,dict):
        yield obj
        for value in obj.values(): yield from walk(value)
    elif isinstance(obj,list):
        for value in obj: yield from walk(value)

def player_name(value):
    if isinstance(value,str): return value.strip()
    if isinstance(value,dict):
        for key in ("displayName","fullName","name","playerName"):
            if value.get(key): return str(value[key]).strip()
    return ""

def exact_xi(rows):
    if not isinstance(rows,list): return []
    names=[player_name(item) for item in rows]
    names=[name for name in names if name]
    return names if len(names)==11 and len({norm(n) for n in names})==11 else []

def extract_team_xi(team):
    if not isinstance(team,dict): return []
    candidates=[]
    # Accept only explicitly named lineup fields; never infer XI from a squad/player list.
    explicit={"playingxi","playing11","playingeleven","startinglineup","lineup","confirmedxi","officialxi"}
    for key,value in team.items():
        if norm(key) in explicit:
            names=exact_xi(value)
            if names: candidates.append(names)
    for node in walk(team):
        label=" ".join(str(node.get(k) or "") for k in ("category","type","sectionName","label","title")).casefold()
        if "playing" in label and ("xi" in label or "11" in label):
            for value in node.values():
                names=exact_xi(value)
                if names: candidates.append(names)
    unique={tuple(names) for names in candidates}
    return list(unique)[0] if len(unique)==1 else []

def announced_time(payload):
    explicit={"xiannouncedat","xiannouncementtime","playingxiannouncedat","playingxiannouncementtime","lineupannouncedat","lineupannouncementtime","teamannouncedat","teamannouncementdatetime","teamannouncementtime"}
    for node in walk(payload):
        for key,value in node.items():
            if norm(key) not in explicit or value in (None,""): continue
            try:
                if isinstance(value,(int,float)):
                    stamp=datetime.fromtimestamp(value/1000 if value>10**12 else value,tz=timezone.utc)
                else:
                    stamp=datetime.fromisoformat(str(value).strip().replace("Z","+00:00"))
                if stamp.tzinfo is not None and stamp.utcoffset() is not None:
                    return stamp.astimezone(timezone.utc).isoformat()
            except (TypeError,ValueError,OverflowError,OSError):
                pass
    return None

def toss_present(fixture,home,away):
    if fixture.get("tossResult") or fixture.get("tossDecision"): return True
    return bool(home.get("isTossWinner") or away.get("isTossWinner"))

def collect_official_xi(payload, expected):
    fixture=payload.get("fixture") or {}
    home=payload.get("homeTeam") or fixture.get("homeTeam") or {}
    away=payload.get("awayTeam") or fixture.get("awayTeam") or {}
    names={
        str(home.get("nameOverride") or home.get("name") or ""):extract_team_xi(home),
        str(away.get("nameOverride") or away.get("name") or ""):extract_team_xi(away),
    }
    selected={}
    for team in expected:
        hits=[players for source_name,players in names.items() if norm_team(source_name)==norm_team(team) and len(players)==11]
        if len(hits)!=1: return None
        selected[team]=hits[0]
    if not toss_present(fixture,home,away): return None
    announced=announced_time(payload)
    if not announced or not valid_announcement_timestamp(announced): return None
    return selected,announced

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    match=data.get("target_match") or {}
    fixture_id=str(match.get("cricket_australia_fixture_id") or "").strip()
    expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
    if not fixture_id or not all(expected):
        print("No exact Cricket Australia fixture ID; first-party XI poll skipped.")
        return 0
    url=BASE+"/views/scorecard?"+urllib.parse.urlencode({"fixtureId":fixture_id,"jsconfig":"eccn:true","format":"json"})
    payload=get_json(url)
    fixture=payload.get("fixture") or {}
    if str(fixture.get("id") or "")!=fixture_id:
        print("Official scorecard fixture ID mismatch; XI not promoted.")
        return 0
    if payload.get("dataSupport") and payload["dataSupport"].get("isReliableData") is False:
        print("Official scorecard is marked unreliable; XI not promoted.")
        return 0
    source=str(match.get("cricket_australia_match_url") or ("https://www.cricket.com.au/matches/CA:"+fixture_id))
    if not valid_source_url(source):
        print("Official match-centre URL is not on the first-party allowlist; XI not promoted.")
        return 0
    result=collect_official_xi(payload,expected)
    if not result:
        print("Cricket Australia has not supplied exact playing XIs with an explicit announcement timestamp; keeping full published squads.")
        return 0
    selected,announced=result
    key="|".join(expected+[str(match.get("date") or "")])
    current=data.get("official_playing_xi") or {}
    if current.get("status")=="confirmed" and current.get("target_match_key")==key:
        prior=current.get("teams") or {}
        if all({norm_team(x) for x in prior.get(team,[])}=={norm_team(x) for x in selected[team]} for team in expected):
            print("Previously verified first-party XI is unchanged.")
            return 0
    apply_confirmed_xi(data,expected,selected,source,announced)
    data["official_playing_xi"]={
        "status":"confirmed","target_match_key":key,"source":source,
        "announced_at":announced,"observed_at":datetime.now(timezone.utc).isoformat(),
        "retrieval_provider":"Cricket Australia official match-centre scorecard API",
        "teams":selected
    }
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("Confirmed official Cricket Australia playing XI for both teams with source announcement timestamp.")
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc:
        print("First-party XI poll failed safely: "+str(exc),file=sys.stderr)
        sys.exit(0)
