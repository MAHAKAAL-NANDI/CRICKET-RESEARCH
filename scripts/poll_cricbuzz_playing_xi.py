#!/usr/bin/env python3
"""Fetch official Playing XI from API.SH's documented Cricbuzz squads endpoint."""
import json, os, re, sys, urllib.parse, urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
BASE="https://api.api.sh/cricbuzz/v1/squads"

def norm(s):
    return re.sub(r"[^a-z0-9]+"," ",str(s or "").casefold()).strip()

def api_get(params):
    key=os.getenv("APISH_API_KEY","").strip()
    if not key:
        raise SystemExit("APISH_API_KEY GitHub Actions secret is missing.")
    req=urllib.request.Request(BASE+"?"+urllib.parse.urlencode(params),
        headers={"x-api-key":key,"Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=90) as res:
        data=json.loads(res.read().decode("utf-8"))
    if data.get("success") is False:
        raise RuntimeError("API.SH squads request failed: "+str(data.get("error","unknown error")))
    return data

def set_output(name,value):
    path=os.getenv("GITHUB_OUTPUT")
    if path:
        with open(path,"a",encoding="utf-8") as out:
            out.write(f"{name}={value}\n")

def main():
    raw=DATA.read_text(encoding="utf-8").strip()
    # Tolerate the accidental literal backslash-n suffix found in older committed data.
    if raw.endswith("\\\\n"):
        raw=raw[:-2].rstrip()
    data=json.loads(raw)
    match=data.get("target_match",{})
    match_id=os.getenv("CRICBUZZ_MATCH_ID","").strip() or str(match.get("cricbuzz_match_id","")).strip()
    if not re.fullmatch(r"\d{4,}",match_id):
        raise SystemExit("Invalid/missing Cricbuzz match ID.")
    payload=api_get({"match_id":match_id})
    api_teams=payload.get("teams") or []
    xi={}
    expected=[t.get("name","") for t in data.get("teams",[])[:2]]
    for name in expected:
        found=[]
        for team in api_teams:
            players=(team.get("players") or {}).get("playing_xi") or []
            if norm(team.get("name"))==norm(name) and len(players)==11 and len({norm(p.get("name")) for p in players})==11:
                found.append((team,players))
        if len(found)!=1:
            # Before the toss Cricbuzz publishes squads but not the confirmed XI.
            # This is a normal pending state; let the five-minute poll retry.
            print(f"Official XI pending for {name}; waiting for toss confirmation.")
            # Never let a stale XI from an earlier run pass the readiness gate.
            data["official_playing_xi"]={
                "status":"pending",
                "source":f"API.SH Cricbuzz squads endpoint, match_id={match_id}",
                "checked_at":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
                "teams":{},
            }
            DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\\n",encoding="utf-8")
            set_output("confirmed","false")
            return
        xi[name]=found[0][1]
    for team in data.get("teams",[])[:2]:
        name=team["name"]
        prior={norm(p.get("name")):p for p in team.get("players",[]) if p.get("name")}
        players=[]
        for item in xi[name]:
            player_name=(item.get("name") or item.get("full_name") or "").strip()
            if not player_name:
                raise SystemExit("A Playing XI entry has no player name; no changes made.")
            old=prior.get(norm(player_name),{})
            updated=old.copy()
            updated.update({
                "name":player_name,
                "player_id":item.get("id") or item.get("player_id"),
                "role":item.get("role") or old.get("role",""),
            })
            updated.setdefault("recent_matches",[])
            players.append(updated)
        team["players"]=players
    data["official_playing_xi"]={
        "status":"confirmed",
        "source":f"API.SH Cricbuzz squads endpoint, match_id={match_id}, playing_xi arrays",
        "announced_at":payload.get("fetched_at") or __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "teams":{t["name"]:[p["name"] for p in t["players"]] for t in data["teams"][:2]},
    }
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    set_output("confirmed","true")
    print("Verified official Playing XI for both teams through API.SH.")

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("Official XI polling failed: "+str(exc),file=sys.stderr)
        raise
