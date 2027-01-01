#!/usr/bin/env python3
"""Populate target teams' last-five completed results in target format/gender."""
import io, json, re, urllib.request, zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
try:
    from venue_names import target_match_gender
except ModuleNotFoundError:
    from scripts.venue_names import target_match_gender
DATA=ROOT/"data"/"research.json"
ARCHIVE_URL="https://cricsheet.org/downloads/all_json.zip"

def norm(value):
    value = re.sub(r"\s+(women|womens|female|men|mens|male)$", "", str(value or "").casefold().strip())
    return " ".join(re.sub(r"[^a-z0-9]+"," ",value).split())


# Cricsheet records often use governing-association names, while Super Smash
# fixtures use franchise names. These are explicit competition aliases.
TEAM_ALIASES = {
    "wellington blaze": "wellington",
    "otago sparks": "otago",
    "canterbury magicians": "canterbury",
    "central hinds": "central districts",
    "northern brave": "northern districts",
    "northern brave women": "northern districts",
    "auckland hearts": "auckland",
}


def team_norm(value):
    key = norm(value)
    return TEAM_ALIASES.get(key, key)


def is_completed_result(info):
    """Reject abandoned/no-result and DLS-decided matches from recent-result panels."""
    if isinstance(info, str):
        result = info.casefold()
        method = ""
    else:
        info = info if isinstance(info, dict) else {}
        outcome = info.get("outcome") if isinstance(info.get("outcome"), dict) else {}
        result = str(outcome.get("result") or "").casefold()
        method = str(outcome.get("method") or info.get("method") or "").casefold()
    if re.search(r"no result|abandoned|cancelled|canceled", result):
        return False
    if re.search(r"\b(d/?l|dls|duckworth(?:-lewis)?(?:-stern)?)\b", method + " " + result):
        return False
    return True

TARGET_FORMAT="T20"
TARGET_GENDER="male"
def is_t20(info):
    typ=norm(info.get("match_type"))
    gender=norm(info.get("gender"))
    # Match the strict provenance policy used by player-history and venue collectors:
    # absent gender metadata is not evidence that a scorecard belongs to the target group.
    if gender not in (TARGET_GENDER, "f" if TARGET_GENDER=="female" else "m"): return False
    if TARGET_FORMAT in ("ODI","WODI"): return typ in ("odi","one day international","one day") or "one day international" in typ
    if TARGET_FORMAT in ("TEST","WTEST"): return typ in ("test","tests") or "test" in typ
    return "t20" in typ

def parse_match(payload):
    info=payload.get("info") or {}
    dates=info.get("dates") or []
    date=str(dates[0]) if dates else ""
    sides=info.get("teams") or []
    if not date or len(sides)!=2 or not is_t20(info): return None
    scores={}
    for innings in payload.get("innings") or []:
        # Ignore Super Over innings so they cannot replace regulation scores.
        if innings.get("super_over") is True:
            continue
        team=str(innings.get("team") or "")
        if team not in sides: continue
        runs=wickets=legal=0
        for over in innings.get("overs") or []:
            for delivery in over.get("deliveries") or []:
                runs+=int((delivery.get("runs") or {}).get("total") or 0)
                wickets+=len(delivery.get("wickets") or [])
                extras=delivery.get("extras") or {}
                if "wides" not in extras and "noballs" not in extras: legal+=1
        scores[team]={"runs":runs,"wickets":wickets,"overs":f"{legal//6}.{legal%6}"}
    if any(team not in scores for team in sides): return None
    outcome=info.get("outcome") or {}
    winner=str(outcome.get("winner") or "")
    by=outcome.get("by") or {}
    if winner:
        margin=f" by {by['runs']} runs" if by.get("runs") is not None else (f" by {by['wickets']} wickets" if by.get("wickets") is not None else "")
        result=winner+" won"+margin
    else:
        result=str(outcome.get("result") or "No result")
    event=(info.get("event") or {}).get("name") or "Cricsheet " + TARGET_FORMAT
    venue=str(info.get("venue") or "")
    return {"date":date,"teams":sides,"scores":scores,"winner":winner,"result":result,"competition":event,"venue":venue}

def main():
    global TARGET_FORMAT, TARGET_GENDER
    data=json.loads(DATA.read_text(encoding="utf-8"))
    match=data.get("target_match") or {}
    TARGET_FORMAT=str(match.get("format") or "T20").upper()
    TARGET_GENDER=target_match_gender(match)
    archive_url=ARCHIVE_URL
    if TARGET_FORMAT in {"ODI","WODI"} and TARGET_GENDER=="female":
        archive_url="https://cricsheet.org/downloads/odis_female_json.zip"
    elif TARGET_FORMAT in {"ODI","WODI"}:
        archive_url="https://cricsheet.org/downloads/odis_json.zip"
    targets=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
    if not all(targets): raise SystemExit("Target team names are missing.")
    req=urllib.request.Request(archive_url,headers={
        "User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://cricsheet.org/downloads/",
        })
    with urllib.request.urlopen(req,timeout=90) as response: raw=response.read()
    collected={team:[] for team in targets}
    if not raw.startswith(b"PK\x03\x04"):
        preview=raw[:160].decode("utf-8","replace").replace("\n"," ")
        raise SystemExit("Cricsheet archive response was not a ZIP (endpoint/proxy issue): "+preview)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for filename in archive.namelist():
            if not filename.lower().endswith(".json"): continue
            try: payload=json.loads(archive.read(filename).decode("utf-8"))
            except (UnicodeDecodeError,json.JSONDecodeError): continue
            parsed=parse_match(payload)
            if (not parsed or parsed["date"]>=str(match.get("date") or "")
                    or not is_completed_result(payload.get("info") or {})):
                continue
            for team in targets:
                actual=next((side for side in parsed["teams"] if team_norm(side)==team_norm(team)),None)
                if not actual: continue
                opponent=next(side for side in parsed["teams"] if side!=actual)
                own=parsed["scores"][actual]; opp=parsed["scores"][opponent]
                won=norm(parsed["winner"])==norm(actual)
                lost=bool(parsed["winner"]) and not won
                result="Won" if won else ("Lost" if lost else parsed["result"])
                collected[team].append({
                    "date":parsed["date"],"opponent":opponent,
                    "score":f'{own["runs"]}/{own["wickets"]} ({own["overs"]})',
                    "opponent_score":f'{opp["runs"]}/{opp["wickets"]} ({opp["overs"]})',
                    "result":result,"venue":parsed["venue"],"competition":parsed["competition"],
                    "source":archive_url,"match_id":Path(filename).stem
                })
    for team in targets:
        unique={}
        for record in sorted(collected[team],key=lambda x:x["date"],reverse=True):
            unique.setdefault((record["date"],norm(record["opponent"])),record)
        team_last_5 = data.get("team_last_5")
        if not isinstance(team_last_5, dict):
            team_last_5 = {}
            data["team_last_5"] = team_last_5
        team_last_5[team]=list(unique.values())[:5]
        print(f'{team}: {len(data["team_last_5"][team])}/5 unique sourced completed {TARGET_FORMAT} matches')
    data["team_last_5_source"]=archive_url
    data["team_last_5_checked_at"]=datetime.now(timezone.utc).isoformat()
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    if any(len(data["team_last_5"][team])<5 for team in targets):
        print("Warning: sample incomplete; report readiness remains fail-closed.")

if __name__=="__main__": main()
