#!/usr/bin/env python3
"""Fetch official Playing XI from API.SH's documented Cricbuzz squads endpoint."""
import json, os, re, sys, urllib.parse, urllib.request
from pathlib import Path
from datetime import datetime, timedelta, timezone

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
    blocked=data.get("apish_quota_blocked_at")
    try:
        blocked_at=datetime.fromisoformat(str(blocked).replace("Z","+00:00")) if blocked else None
        if blocked_at and blocked_at.tzinfo is None: blocked_at=blocked_at.replace(tzinfo=timezone.utc)
    except ValueError:
        blocked_at=None
    if blocked_at and datetime.now(timezone.utc)-blocked_at<timedelta(hours=6) and os.getenv("FORCE_REFRESH","").casefold()!="true":
        prior=data.get("official_playing_xi") or {}
        prior_teams=prior.get("teams") or {}
        target_key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
        valid = (
            str(prior.get("status","")).casefold()=="confirmed"
            and prior.get("target_match_key")==target_key
            and all(
                len(prior_teams.get(team,[]))==11
                and len(set(norm(x) for x in prior_teams.get(team,[])))==11
                for team in (match.get("team_1"),match.get("team_2"))
            )
        )
        print("API.SH quota backoff active; skipping paid XI request.")
        set_output("confirmed","true" if valid else "false")
        return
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
            print(f"Official XI pending for {name}; waiting for toss confirmation.")
            prior=data.get("official_playing_xi") or {}
            target_key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
            prior_teams=prior.get("teams") or {}
            prior_valid=(str(prior.get("status","")).casefold()=="confirmed"
                and prior.get("target_match_key")==target_key
                and all(len(prior_teams.get(team,[]))==11 and len(set(norm(x) for x in prior_teams.get(team,[])))==11
                        for team in expected))
            if prior_valid:
                print("Retaining previously source-confirmed XI for this exact fixture; no newer XI payload was returned.")
                set_output("confirmed","true")
                return
            # A confirmation without a matching fixture key is stale and must be invalidated.
            data["official_playing_xi"]={
                "status":"pending",
                "source":f"API.SH Cricbuzz squads endpoint, match_id={match_id}",
                "checked_at":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
                "target_match_key":target_key,
                "teams":{},
            }
            DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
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
    target_key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
    confirmed_teams={t["name"]:[p["name"] for p in t["players"]] for t in data["teams"][:2]}
    prior_xi=data.get("official_playing_xi") or {}
    same_fixture=(prior_xi.get("target_match_key")==target_key
                  and str(prior_xi.get("status","")).casefold()=="confirmed"
                  and prior_xi.get("teams")==confirmed_teams)
    announced_at=(prior_xi.get("announced_at") if same_fixture else None) or payload.get("fetched_at") or __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    data["official_playing_xi"]={
        "status":"confirmed",
        "target_match_key":target_key,
        "source":f"API.SH Cricbuzz squads endpoint, match_id={match_id}, playing_xi arrays",
        "announced_at":announced_at,
        "teams":confirmed_teams,
    }
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    set_output("confirmed","true")
    print("Verified official Playing XI for both teams through API.SH.")

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("Official XI source unavailable: "+str(exc),file=sys.stderr)
        # API.SH can return 402 when its monthly credits are exhausted. Preserve
        # only an already confirmed XI tied to this exact fixture; never invent one.
        try:
            data=json.loads(DATA.read_text(encoding="utf-8"))
            if "402" in str(exc) or "Payment Required" in str(exc):
                data["apish_quota_blocked_at"]=datetime.now(timezone.utc).isoformat()
                DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
                print("API.SH returned 402; recording quota backoff to avoid repeated paid calls.")
            match=data.get("target_match") or {}
            key="|".join(str(match.get(k) or "") for k in ("team_1","team_2","date"))
            prior=data.get("official_playing_xi") or {}
            teams=prior.get("teams") or {}
            expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
            valid=(str(prior.get("status","")).casefold()=="confirmed"
                   and prior.get("target_match_key")==key
                   and all(len(teams.get(team,[]))==11 and len(set(norm(x) for x in teams.get(team,[])))==11
                           for team in expected))
            set_output("confirmed","true" if valid else "false")
            print("Using previously verified XI for this fixture." if valid else "No current XI confirmation available; report remains blocked.")
        except Exception:
            set_output("confirmed","false")
            print("Could not validate previously stored XI; report remains blocked.")
