#!/usr/bin/env python3
"""Poll Cricbuzz match-centre XI data; accept only an exact, toss-confirmed XI."""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://www.cricbuzz.com/api/mcenter"
UA="Mozilla/5.0 (compatible; NandiCricketResearch/1.0)"

def get_json(url):
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/json,text/plain,*/*"})
    with urllib.request.urlopen(req,timeout=20) as response:
        if response.status!=200: raise RuntimeError("HTTP "+str(response.status))
        return json.loads(response.read().decode("utf-8"))

def walk(obj):
    if isinstance(obj,dict):
        yield obj
        for v in obj.values(): yield from walk(v)
    elif isinstance(obj,list):
        for v in obj: yield from walk(v)

def text(v):
    if isinstance(v,str): return v.strip()
    if isinstance(v,dict):
        for k in ("fullName","name","playerName","batName","nickName"):
            if v.get(k): return str(v[k]).strip()
    return ""

def lineup_candidates(payload):
    keys={"playingxi","playing11","playing11players","playingxiplayer","playingplayers"}
    found={}
    for node in walk(payload):
        for key,value in node.items():
            if re.sub(r"[^a-z]","",key.casefold()) not in keys or not isinstance(value,list): continue
            names=[text(x) for x in value]
            names=[x for x in names if x]
            if len(names)==11 and len({re.sub(r"[^a-z0-9]","",x.casefold()) for x in names})==11:
                team=(node.get("teamName") or node.get("name") or node.get("team") or "")
                if isinstance(team,dict): team=text(team)
                if team: found[str(team)]=names
    return found

def toss_confirmed(payload):
    for node in walk(payload):
        for key in ("tossWinnerName","tossWinner","tossResults","tossDecision","toss"):
            val=node.get(key)
            if val not in (None,"",{},[]): return True
    return False

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    match=data.get("target_match") or {}
    match_id=str(match.get("cricbuzz_match_id") or os.getenv("CRICBUZZ_MATCH_ID","")).strip()
    if not re.fullmatch(r"\d{4,}",match_id): raise SystemExit("Missing valid CRICBUZZ_MATCH_ID for this fixture.")
    expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
    key="|".join(expected+[str(match.get("date") or "")])
    # Match-centre teams endpoint contains the playing XI/bench split after toss.
    teams_url=f"{BASE}/{match_id}/teams"
    info_url=f"{BASE}/comm/{match_id}"
    teams_payload=get_json(teams_url)
    info_payload=get_json(info_url)
    lineups=lineup_candidates(teams_payload)
    if not toss_confirmed(info_payload) and not toss_confirmed(teams_payload):
        print("Toss not yet present in match-centre payload; retaining full published squads.")
        return 0
    selected={}
    for expected_team in expected:
        hits=[names for team,names in lineups.items() if re.sub(r"[^a-z0-9]","",team.casefold())==re.sub(r"[^a-z0-9]","",expected_team.casefold())]
        if len(hits)!=1:
            print("No unambiguous exact 11-player list for "+expected_team+"; retaining full squads.")
            return 0
        selected[expected_team]=hits[0]
    # Confirm exact fixture identity from the saved target; never infer a team pairing.
    source=f"https://www.cricbuzz.com/cricket-match-facts/{match_id}/"
    xi={
        "status":"confirmed","target_match_key":key,"source":source,
        "announced_at":datetime.now(timezone.utc).isoformat(),
        "retrieval_provider":"Cricbuzz match-centre teams endpoint; XI observed after toss",
        "teams":selected
    }
    data["official_playing_xi"]=xi
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("Saved exact 11-player lists for both teams after toss; extra squad names will be removed by report builder.")
if __name__=="__main__":
    try: main()
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        print("Playing-XI poll failed safely: "+str(exc),file=sys.stderr);sys.exit(1)
