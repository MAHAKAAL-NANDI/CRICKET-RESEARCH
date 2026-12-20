#!/usr/bin/env python3
"""Promote ILT20 XI only from the exact first-party match centre with explicit XI time."""
import json, re, sys, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

try:
    from .poll_cricbuzz_playing_xi import apply_confirmed_xi
    from .xi_validation import valid_announcement_timestamp, valid_source_url
except ImportError:
    from poll_cricbuzz_playing_xi import apply_confirmed_xi
    from xi_validation import valid_announcement_timestamp, valid_source_url

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"

class ScriptJSON(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_script=False
        self.current=[]
        self.items=[]
        self.script_type=""
        self.script_id=""
    def handle_starttag(self,tag,attrs):
        if tag.casefold()=="script":
            attrs=dict(attrs)
            self.in_script=True
            self.current=[]
            self.script_type=str(attrs.get("type") or "")
            self.script_id=str(attrs.get("id") or "")
    def handle_data(self,data):
        if self.in_script: self.current.append(data)
    def handle_endtag(self,tag):
        if tag.casefold()=="script" and self.in_script:
            self.items.append((self.script_type,self.script_id,"".join(self.current)))
            self.in_script=False

def norm(value):
    return re.sub(r"[^a-z0-9]+","",str(value or "").casefold())

def norm_team(value):
    value=str(value or "").strip()
    if re.search(r"\\s+women$",value,flags=re.I): return norm(value)
    return norm(re.sub(r"\\s+men$","",value,flags=re.I))

def walk(obj):
    if isinstance(obj,dict):
        yield obj
        for value in obj.values(): yield from walk(value)
    elif isinstance(obj,list):
        for value in obj: yield from walk(value)

def payloads_from_html(html):
    parser=ScriptJSON()
    parser.feed(html)
    payloads=[]
    for kind,script_id,raw in parser.items:
        text=raw.strip()
        if not text: continue
        candidates=[text]
        if not ("json" in kind.casefold() or "state" in script_id.casefold() or "data" in script_id.casefold()):
            match=re.search(r"(?:__INITIAL_STATE__|__NEXT_DATA__|matchData|fixtureData)\\s*=\\s*(\\{.*?\\})\\s*;",text,re.S)
            if match: candidates.append(match.group(1))
        for candidate in candidates:
            try:
                parsed=json.loads(candidate)
            except (ValueError,TypeError):
                continue
            if isinstance(parsed,(dict,list)): payloads.append(parsed)
    return payloads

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
    return names if len(names)==11 and len({norm(x) for x in names})==11 else []

def extract_team_xi(team):
    if not isinstance(team,dict): return []
    explicit={"playingxi","playing11","playingeleven","startinglineup","lineup","confirmedxi","officialxi"}
    found=[]
    for key,value in team.items():
        if norm(key) in explicit:
            names=exact_xi(value)
            if names: found.append(names)
    for node in walk(team):
        label=" ".join(str(node.get(k) or "") for k in ("category","type","sectionName","label","title")).casefold()
        if "playing" in label and ("xi" in label or "11" in label):
            for value in node.values():
                names=exact_xi(value)
                if names: found.append(names)
    unique={tuple(x) for x in found}
    return list(unique)[0] if len(unique)==1 else []

def announced_time(payload):
    fields={"xiannouncedat","xiannouncementtime","playingxiannouncedat","playingxiannouncementtime",
            "lineupannouncedat","lineupannouncementtime","teamannouncedat","teamannouncementdatetime",
            "teamannouncementtime"}
    for node in walk(payload):
        for key,value in node.items():
            if norm(key) not in fields or value in (None,""): continue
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

def fixture_node(payload, fixture_id):
    for node in walk(payload):
        for key,value in node.items():
            if norm(key) in {"fixtureid","matchcentreid","matchcenterid","matchid"} and str(value)==str(fixture_id):
                return node
    return None

def team_node(fixture, expected):
    found={}
    for node in walk(fixture):
        name=str(node.get("nameOverride") or node.get("teamName") or node.get("name") or "")
        if name and norm_team(name) in {norm_team(x) for x in expected}:
            found.setdefault(norm_team(name),[]).append(node)
    result={}
    for team in expected:
        hits=found.get(norm_team(team),[])
        if len(hits)!=1: return None
        result[team]=extract_team_xi(hits[0])
        if len(result[team])!=11: return None
    return result

def collect_official_xi(payload, fixture_id, expected):
    fixture=fixture_node(payload,fixture_id)
    if not fixture: return None
    if fixture.get("isReliableData") is False or payload.get("isReliableData") is False: return None
    selected=team_node(fixture,expected)
    if not selected: return None
    toss=any(fixture.get(k) for k in ("tossResult","tossDecision","tossWinner","toss"))
    if not toss: return None
    announced=announced_time(fixture)
    if not announced or not valid_announcement_timestamp(announced): return None
    return selected,announced

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    match=data.get("target_match") or {}
    fixture_id=str(match.get("ilt20_match_centre_id") or "").strip()
    expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
    source=str(match.get("ilt20_match_url") or "")
    if not fixture_id or not all(expected) or not valid_source_url(source) or "ilt20.ae" not in source:
        print("No exact official ILT20 match-centre identity; XI poll skipped.")
        return 0
    request=urllib.request.Request(source,headers={"User-Agent":UA,"Accept":"text/html"})
    with urllib.request.urlopen(request,timeout=30) as response:
        if response.status!=200: raise RuntimeError("Official ILT20 match-centre HTTP "+str(response.status))
        final_url=response.geturl()
        html=response.read().decode("utf-8","replace")
    if not valid_source_url(final_url) or "ilt20.ae" not in final_url:
        print("ILT20 match-centre redirected outside the official publisher; XI not promoted.")
        return 0
    payloads=payloads_from_html(html)
    matches=[]
    for payload in payloads:
        result=collect_official_xi(payload,fixture_id,expected)
        if result: matches.append(result)
    unique={(tuple((team,tuple(names)) for team,names in sorted(item[0].items())),item[1]) for item in matches}
    if len(unique)!=1:
        print("Official ILT20 match centre has not supplied exact 11s with an explicit announcement timestamp; keeping season rosters.")
        return 0
    selected,announced=matches[0]
    key="|".join(expected+[str(match.get("date") or "")])
    current=data.get("official_playing_xi") or {}
    if current.get("status")=="confirmed" and current.get("target_match_key")==key:
        prior=current.get("teams") or {}
        if all({norm_team(x) for x in prior.get(team,[])}=={norm_team(x) for x in selected[team]} for team in expected):
            print("Previously verified first-party ILT20 XI is unchanged.")
            return 0
    apply_confirmed_xi(data,expected,selected,source,announced)
    data["official_playing_xi"]={
        "status":"confirmed","target_match_key":key,"source":source,
        "announced_at":announced,"observed_at":datetime.now(timezone.utc).isoformat(),
        "retrieval_provider":"DP World ILT20 official match-centre",
        "teams":selected
    }
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("Confirmed official ILT20 playing XI for both teams with explicit announcement time.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
