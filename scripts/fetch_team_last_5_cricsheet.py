#!/usr/bin/env python3
"""Populate target teams' last-five completed results in target format/gender."""
import io, json, re, urllib.request, zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
try:
    from venue_names import target_match_gender, canonical_ground
except ModuleNotFoundError:
    from scripts.venue_names import target_match_gender, canonical_ground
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

def cricsheet_format(info):
    """Return the explicit T20-family format label from Cricsheet metadata."""
    raw = norm((info or {}).get("match_type"))
    if raw.startswith("it20"):
        return "IT20"
    if raw.startswith("t20i"):
        return "T20I"
    return "T20" if raw.startswith("t20") else ""


def build_venue_record(payload, parsed, archive_url, filename, target_venue, target_date):
    """Build a fully sourced, exact-ground row from one Cricsheet scorecard."""
    info = payload.get("info") or {}
    if not parsed or not is_completed_result(info):
        return None
    if str(parsed.get("date") or "") >= str(target_date or ""):
        return None
    wanted_ground = canonical_ground(target_venue)
    actual_ground = canonical_ground(parsed.get("venue"))
    if not wanted_ground or actual_ground != wanted_ground:
        return None
    match_format = cricsheet_format(info)
    if match_format not in {"T20", "T20I", "IT20"}:
        return None
    innings_order = []
    for innings in payload.get("innings") or []:
        if innings.get("super_over") is True:
            continue
        team = str(innings.get("team") or "")
        if team in parsed.get("scores", {}) and team not in innings_order:
            innings_order.append(team)
    if len(innings_order) != 2:
        return None
    first, second = innings_order
    first_score, second_score = parsed["scores"][first], parsed["scores"][second]
    return {
        "date": parsed["date"],
        "teams": first + " vs " + second,
        "score": (
            f'{first_score["runs"]}/{first_score["wickets"]} ({first_score["overs"]}) vs '
            f'{second_score["runs"]}/{second_score["wickets"]} ({second_score["overs"]})'
        ),
        "result": parsed["result"],
        "venue": parsed["venue"],
        "format": match_format,
        "gender": TARGET_GENDER,
        "competition": parsed["competition"],
        "source": archive_url,
        "source_url": archive_url,
        "match_id": Path(filename).stem,
        "record_type": "cricsheet_scorecard",
        "source_tier": "primary_ball_by_ball_archive",
        "validation_status": "verified",
        "scorecard_verified": True,
    }


def apply_cricsheet_venue_panels(data, records, target_teams, target_venue, target_date, archive_url):
    """Persist the latest ten venue matches and exhaustive in-archive team appearances."""
    ground = canonical_ground(target_venue)
    eligible = [
        dict(row) for row in records
        if isinstance(row, dict)
        and canonical_ground(row.get("venue")) == ground
        and str(row.get("date") or "") < str(target_date or "")
        and row.get("gender") == TARGET_GENDER
        and str(row.get("format") or "").upper() in {"T20", "T20I", "IT20"}
        and is_completed_result(str(row.get("result") or ""))
    ]
    eligible.sort(key=lambda row: str(row.get("date") or ""), reverse=True)

    def identity(row):
        sides = tuple(sorted(norm(part) for part in str(row.get("teams") or "").split(" vs ")))
        scores = tuple(sorted(re.findall(r"^\s*(\d+)", part)[0] for part in str(row.get("score") or "").split(" vs ") if re.match(r"^\s*\d+", part)))
        return (str(row.get("date") or ""), sides, scores)

    merged = eligible + [
        dict(row) for row in (data.get("venue_last_10_matches") or [])
        if isinstance(row, dict)
        and canonical_ground(row.get("venue")) == ground
        and str(row.get("date") or "") < str(target_date or "")
        and str(row.get("gender") or "").casefold() == TARGET_GENDER
        and str(row.get("format") or "").upper() in {"T20", "T20I", "IT20"}
        and row.get("validation_status") == "verified"
        and is_completed_result(str(row.get("result") or ""))
    ]
    unique = {}
    for row in merged:
        key = identity(row)
        if key[0] and len(key[1]) == 2 and len(key[2]) == 2:
            unique.setdefault(key, row)
    ordered = sorted(unique.values(), key=lambda row: str(row.get("date") or ""), reverse=True)
    data["venue_last_10_matches"] = ordered[:10]
    data["venue_last_10_source"] = archive_url
    data["venue_last_10_checked_at"] = datetime.now(timezone.utc).isoformat()

    by_team = {}
    coverage = {}
    audited = {}
    for target in target_teams:
        wanted = team_norm(target)
        appearances = []
        for row in eligible:
            sides = [part.strip() for part in str(row.get("teams") or "").split(" vs ")]
            normalized = [team_norm(side) for side in sides]
            if len(sides) != 2 or wanted not in normalized:
                continue
            opponent_index = 1 if normalized[0] == wanted else 0
            appearances.append({**row, "team": target, "opponent": sides[opponent_index]})
        appearances.sort(key=lambda row: str(row.get("date") or ""), reverse=True)
        by_team[target] = appearances[:5]
        coverage[target] = min(5, len(appearances))
        audited[target] = len(appearances)
    data["same_ground_last_5"] = {
        "verified": all(coverage.get(team, 0) > 0 for team in target_teams),
        "coverage_complete": True,
        "by_team": by_team,
        "coverage_by_team": coverage,
        "coverage_source_url": archive_url,
        "coverage_index": {
            "complete": True,
            "provider": "Cricsheet all_json.zip",
            "scope": "all qualifying target-gender T20-family records present in the fully scanned Cricsheet archive",
            "team_appearances_before_fixture": audited,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        },
        "source": "Cricsheet exact-ground scorecards; complete within the scanned archive coverage.",
    }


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
    # Accumulate exact-ground rows before writing the shared venue and form panels.
    venue_records=[]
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
            venue_record = build_venue_record(
                payload, parsed, archive_url, filename,
                str(match.get("venue") or ""), str(match.get("date") or ""),
            )
            if venue_record:
                venue_records.append(venue_record)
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
    apply_cricsheet_venue_panels(
        data, venue_records, targets, str(match.get("venue") or ""),
        str(match.get("date") or ""), archive_url,
    )
    print(f"Cricsheet venue coverage: {len(venue_records)} qualifying {TARGET_GENDER} T20-family matches at {match.get('venue')}.")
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
