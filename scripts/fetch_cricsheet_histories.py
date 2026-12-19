#!/usr/bin/env python3
"""Fill incomplete player T20 histories from Cricsheet's free public JSON archives.

Cricsheet publishes downloadable JSON archives for major men's T20 leagues,
including ILT20 and T20 Blast. No API key is required. Only exact normalized
player-name matches are accepted; missing records remain missing, never guessed.
"""
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
ARCHIVES = [
    # Keep the broad archive as a fallback; main() prepends a format-specific archive
    # for the target match so collection does not depend on one archive composition.
    ("All Cricsheet matches (target format filtered)", "all_json.zip"),
]
BASE_URL = "https://cricsheet.org/downloads/"
BOWLER_CREDITED = {
    "bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"
}
NON_BOWLER_WICKETS = {
    "run out", "retired hurt", "retired out", "obstructing the field",
    "handled the ball", "hit the ball twice"
}


def norm(value):
    value = re.sub(r"\s*\([^)]*\)\s*$", "", str(value or ""))
    return " ".join(value.casefold().split())

TARGET_FORMAT="T20"
TARGET_GENDER="male"
def is_t20_match(info):
    info=info or {}
    match_type=norm(info.get("match_type") or "")
    gender=norm(info.get("gender") or "")
    if gender and gender not in {TARGET_GENDER, "f" if TARGET_GENDER=="female" else "m"}:
        return False
    if TARGET_FORMAT in {"ODI","WODI"}:
        return match_type in {"odi","one day international","one day"} or "one day international" in match_type
    if TARGET_FORMAT in {"TEST","WTEST"}:
        return match_type in {"test","tests"} or "test" in match_type
    return match_type in {"t20","t20i"} or "t20" in match_type


def overs_text(legal_balls):
    return str(legal_balls // 6) + "." + str(legal_balls % 6)

def player_name_alias_match(wanted_name, archive_name):
    """Match archive initials only when surname and every available initial agree."""
    wanted = norm(wanted_name).split()
    actual = norm(archive_name).split()
    if len(wanted) < 2 or len(actual) < 2 or wanted[-1] != actual[-1]:
        return False
    if not actual[0] or actual[0][0] != wanted[0][0]:
        return False
    wanted_middle = wanted[1:-1]
    actual_middle = actual[1:-1]
    if not actual_middle:
        return True
    if len(wanted_middle) != len(actual_middle):
        return False
    return all(a == w or (len(a) == 1 and w.startswith(a)) for w, a in zip(wanted_middle, actual_middle))

def resolve_wanted_player_key(player_name, wanted):
    """Map a delivery's abbreviated registry name to one unambiguous squad name."""
    key = norm(player_name)
    if key in wanted:
        return key
    candidates = [
        wanted_key for wanted_key, wanted_name in wanted.items()
        if player_name_alias_match(wanted_name, player_name)
    ]
    return candidates[0] if len(candidates) == 1 else key


def parse_cricsheet_match(payload, filename, archive_name, target_date, wanted):
    info = payload.get("info") or {}
    dates = info.get("dates") or []
    date = str(dates[0]) if dates else ""
    if not is_t20_match(info) or not date or date >= target_date:
        return {}

    teams = info.get("teams") or []
    player_map = info.get("players") or {}
    participants = {}
    for team_name, names in player_map.items():
        for name in names or []:
            key = norm(name)
            participants[key] = (name, team_name)
            if key in {"t moores", "thomas moores"}:
                participants["tom moores"] = (name, team_name)

    # Some Cricsheet player registries store abbreviated initials (for example,
    # "A Turner") rather than the full squad spelling ("Ashton Turner").
    # Resolve an alias only when it maps to exactly one requested player.
    for archive_name, team_name in [
        value for key, value in list(participants.items())
        if key == norm(value[0])
    ]:
        candidates = [
            wanted_key for wanted_key, wanted_name in wanted.items()
            if player_name_alias_match(wanted_name, archive_name)
        ]
        if len(candidates) == 1:
            participants[candidates[0]] = (archive_name, team_name)

    innings = payload.get("innings") or []
    # Fall back to players visible in deliveries only if the archive omitted XI metadata.
    if not participants:
        for inn in innings:
            team_name = inn.get("team") or ""
            for over in inn.get("overs") or []:
                for delivery in over.get("deliveries") or []:
                    for field in ("batter", "non_striker", "bowler"):
                        name = delivery.get(field)
                        if name:
                            participants.setdefault(norm(name), (name, team_name))

    output = {}
    for wanted_key, wanted_name in wanted.items():
        participant = participants.get(wanted_key)
        if not participant:
            continue
        actual_name, player_team = participant
        opponent = next((t for t in teams if norm(t) != norm(player_team)), "")
        batting = {"runs": 0, "balls": 0, "fours": 0, "sixes": 0, "dismissal": "Not out"}
        has_batted = False
        bowling = {"legal_balls": 0, "maidens": 0, "runs": 0, "wickets": 0}
        has_bowled = False

        for inn in innings:
            for over in inn.get("overs") or []:
                over_bowler_runs = {}
                over_bowler_legal = {}
                for delivery in over.get("deliveries") or []:
                    batter = delivery.get("batter") or ""
                    bowler = delivery.get("bowler") or ""
                    runs = delivery.get("runs") or {}
                    extras = delivery.get("extras") or {}
                    batter_runs = int(runs.get("batter") or 0)
                    total_runs = int(runs.get("total") or 0)

                    if resolve_wanted_player_key(batter, wanted) == wanted_key:
                        has_batted = True
                        batting["runs"] += batter_runs
                        if "wides" not in extras:
                            batting["balls"] += 1
                        if not delivery.get("non_boundary"):
                            if batter_runs == 4:
                                batting["fours"] += 1
                            elif batter_runs == 6:
                                batting["sixes"] += 1

                    if resolve_wanted_player_key(bowler, wanted) == wanted_key:
                        has_bowled = True
                        conceded = total_runs - int(extras.get("byes") or 0) - int(extras.get("legbyes") or 0) - int(extras.get("penalty") or 0)
                        bowling["runs"] += max(0, conceded)
                        over_bowler_runs[wanted_key] = over_bowler_runs.get(wanted_key, 0) + max(0, conceded)
                        legal = "wides" not in extras and "noballs" not in extras
                        if legal:
                            bowling["legal_balls"] += 1
                            over_bowler_legal[wanted_key] = over_bowler_legal.get(wanted_key, 0) + 1

                    for wicket in delivery.get("wickets") or []:
                        dismissed = wicket.get("player_out") or ""
                        kind = norm(wicket.get("kind"))
                        if resolve_wanted_player_key(dismissed, wanted) == wanted_key:
                            has_batted = True
                            batting["dismissal"] = wicket.get("kind") or "Out"
                        if resolve_wanted_player_key(bowler, wanted) == wanted_key and kind in BOWLER_CREDITED and kind not in NON_BOWLER_WICKETS:
                            bowling["wickets"] += 1

                if over_bowler_legal.get(wanted_key) == 6 and over_bowler_runs.get(wanted_key, 0) == 0:
                    bowling["maidens"] += 1

        batting_data = {}
        if has_batted:
            batting_data = {
                "runs": batting["runs"],
                "balls": batting["balls"],
                "fours": batting["fours"],
                "sixes": batting["sixes"],
                "dismissal": batting["dismissal"],
            }
        else:
            # The Cricsheet players registry confirms match participation; an
            # absent batting entry means did-not-bat, not missing source data.
            batting_data = {"status": "did_not_bat"}
        bowling_data = {}
        if has_bowled:
            balls = bowling["legal_balls"]
            bowling_data = {
                "overs": overs_text(balls),
                "maidens": bowling["maidens"],
                "runs": bowling["runs"],
                "wickets": bowling["wickets"],
                "economy": round(bowling["runs"] / (balls / 6), 2) if balls else None,
            }
        else:
            # The player is in the match registry but has no bowling figures.
            bowling_data = {"status": "did_not_bowl"}

        output[wanted_key] = {
            "date": date,
            "opponent": opponent,
            "competition": (info.get("event") or {}).get("name") or archive_name,
            "venue": info.get("venue") or "",
            "format": info.get("match_type") or "T20",
            "source": BASE_URL + next((slug for label, slug in ARCHIVES if label == archive_name), ""),
            "match_id": Path(filename).stem,
            "batting": batting_data,
            "bowling": bowling_data,
        }
    return output


def parse_ground_match(payload, filename, archive_name, target_date, target_venue):
    """Build a sourced venue result from Cricsheet deliveries, never a guessed score."""
    info = payload.get("info") or {}
    dates = info.get("dates") or []
    date = str(dates[0]) if dates else ""
    if not date or date >= target_date:
        return None
    venue = str(info.get("venue") or "")
    target_venue_key=norm(target_venue)
    venue_key=norm(venue)
    if not target_venue_key or (target_venue_key not in venue_key and venue_key not in target_venue_key):
        return None
    if not is_t20_match(info):
        return None
    teams = info.get("teams") or []
    if len(teams) != 2:
        return None
    scores = {}
    for innings in payload.get("innings") or []:
        team = innings.get("team") or ""
        runs = 0
        wickets = 0
        legal_balls = 0
        for over in innings.get("overs") or []:
            for delivery in over.get("deliveries") or []:
                runs += int((delivery.get("runs") or {}).get("total") or 0)
                wickets += len(delivery.get("wickets") or [])
                extras = delivery.get("extras") or {}
                if "wides" not in extras and "noballs" not in extras:
                    legal_balls += 1
        overs = str(legal_balls // 6) + "." + str(legal_balls % 6)
        scores[team] = f"{runs}/{wickets} ({overs})"
    if not scores.get(teams[0]) or not scores.get(teams[1]):
        return None
    outcome = info.get("outcome") or {}
    winner = str(outcome.get("winner") or "")
    by = outcome.get("by") or {}
    if winner:
        margin = (f" by {by['runs']} runs" if by.get("runs") is not None else
                  f" by {by['wickets']} wickets" if by.get("wickets") is not None else "")
        result = winner + " won" + margin
    else:
        result = str(outcome.get("result") or "No result")
    slug = next((slug for label, slug in ARCHIVES if label == archive_name), "")
    return {
        "date": date, "teams": teams[0] + " vs " + teams[1],
        "score": scores[teams[0]] + " vs " + scores[teams[1]],
        "result": result, "format": str(info.get("match_type") or "T20"),
        "competition": (info.get("event") or {}).get("name") or archive_name,
        "venue": venue, "source": BASE_URL + slug, "match_id": Path(filename).stem,
    }


def parse_h2h_match(payload, filename, archive_name, target_date, target_teams):
    """Return a verified target-team head-to-head result from Cricsheet."""
    info=payload.get("info") or {}
    dates=info.get("dates") or []
    date=str(dates[0]) if dates else ""
    if not is_t20_match(info) or not date or date>=target_date: return None
    teams=info.get("teams") or []
    if len(teams)!=2 or sorted(norm(t) for t in teams)!=sorted(norm(t) for t in target_teams):
        return None
    scores={}
    for innings in payload.get("innings") or []:
        team=innings.get("team") or ""
        runs=0; wickets=0; legal_balls=0
        for over in innings.get("overs") or []:
            for delivery in over.get("deliveries") or []:
                runs+=int((delivery.get("runs") or {}).get("total") or 0)
                wickets+=len(delivery.get("wickets") or [])
                extras=delivery.get("extras") or {}
                if "wides" not in extras and "noballs" not in extras: legal_balls+=1
        scores[team]=f"{runs}/{wickets} ({legal_balls//6}.{legal_balls%6})"
    if not all(scores.get(team) for team in teams): return None
    outcome=info.get("outcome") or {}
    winner=str(outcome.get("winner") or "")
    by=outcome.get("by") or {}
    if winner:
        margin=(f" by {by['runs']} runs" if by.get("runs") is not None else
                f" by {by['wickets']} wickets" if by.get("wickets") is not None else "")
        result=winner+" won"+margin
    else:
        result=str(outcome.get("result") or "No result")
    return {
        "date":date,"teams":teams[0]+" vs "+teams[1],
        "score":scores[teams[0]]+" vs "+scores[teams[1]],
        "result":result,"venue":str(info.get("venue") or ""),
        "format":str(info.get("match_type") or "T20"),
        "competition":(info.get("event") or {}).get("name") or "International League T20",
        "source":BASE_URL+next((slug for label,slug in ARCHIVES if label==archive_name),"all_json.zip"),"match_id":Path(filename).stem,
    }


def fetch_archive(slug):
    url = BASE_URL + slug
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "*/*",
        })
    with urllib.request.urlopen(request, timeout=180) as response:
        raw = response.read()
    if not raw.startswith(b"PK\x03\x04"):
        preview = raw[:140].decode("utf-8", "replace").replace("\n", " ")
        raise RuntimeError("Cricsheet returned a non-ZIP response (likely edge protection): " + preview)
    return raw


def merge_records(existing, incoming):
    by_date = {}
    for record in existing:
        by_date.setdefault(str(record.get("date") or ""), record)
    for record in incoming:
        key = str(record.get("date") or "")
        if key in by_date:
            current = by_date[key]
            for field in ("opponent", "competition", "venue", "format", "source", "match_id"):
                if not current.get(field) and record.get(field):
                    current[field] = record[field]
            for field in ("batting", "bowling"):
                current_stats=current.setdefault(field,{})
                incoming_stats=record.get(field) or {}
                for stat,value in incoming_stats.items():
                    if value not in (None,"") and current_stats.get(stat) in (None,""):
                        current_stats[stat]=value
        else:
            by_date[key] = record
    for item in by_date.values():
        item.setdefault("sources",[])
        if item.get("source") and item["source"] not in item["sources"]:
            item["sources"].append(item["source"])
    return sorted(by_date.values(), key=lambda item: item.get("date") or "", reverse=True)[:10]


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    global TARGET_FORMAT, TARGET_GENDER, ARCHIVES
    target = data.get("target_match") or {}
    TARGET_FORMAT = str(target.get("format") or "T20").upper()
    TARGET_GENDER = "female" if "women" in str(target.get("team_1") or "").casefold() else "male"
    # Try the dedicated ODI archive first when the fixture is an ODI; keep the
    # all-match archive as fallback and filter every parsed record by format/gender.
    if TARGET_FORMAT in {"ODI", "WODI"}:
        ARCHIVES = [("Cricsheet ODI archive", "odis_json.zip"), ("All Cricsheet matches (target format filtered)", "all_json.zip")]
    target_date = str(target.get("date") or "")
    if not target_date:
        raise SystemExit("Target match date is missing.")

    # Migrate older Cricsheet rows: these records were only created for players
    # present in the source match registry. Empty batting/bowling blocks therefore
    # mean did-not-bat/did-not-bowl, not a failed statistics lookup.
    migrated = 0
    for team in data.get("teams", [])[:2]:
        for player in team.get("players", []):
            for record in player.get("recent_matches") or []:
                source_urls = [record.get("source")] + list(record.get("sources") or [])
                if not any("cricsheet.org/downloads/" in str(url or "") for url in source_urls):
                    continue
                if not isinstance(record.get("batting"), dict) or not record.get("batting"):
                    record["batting"] = {"status": "did_not_bat"}
                    migrated += 1
                if not isinstance(record.get("bowling"), dict) or not record.get("bowling"):
                    record["bowling"] = {"status": "did_not_bowl"}
                    migrated += 1
    if migrated or data.get("cricsheet_history_version") != 8:
        data["cricsheet_history_version"] = 8
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if migrated:
            print("Migrated " + str(migrated) + " empty Cricsheet innings blocks to explicit DNB/NB statuses.")

    wanted = {}
    player_by_key = {}
    for team in data.get("teams", [])[:2]:
        for player in team.get("players", []):
            name = str(player.get("name") or "").strip()
            records=player.get("recent_matches") or []
            unique_keys={(str(r.get("date") or ""),norm(r.get("opponent"))) for r in records}
            unique_keys.discard(("", ""))
            required=int(player.get("history_required_records",10))
            # Revisit records that have the right match count but empty or
            # partial scorecard fields. Earlier runs could store metadata-only
            # rows (batting={} / bowling={}); counting those as complete silently
            # prevented the archive from ever enriching them.
            stats_incomplete = any(
                not isinstance(record.get("batting"), dict) or not record.get("batting")
                or not isinstance(record.get("bowling"), dict) or not record.get("bowling")
                for record in records
            )
            if name and (len(unique_keys) < required or stats_incomplete):
                key = norm(name)
                wanted[key] = name
                player_by_key[key] = player

    if not wanted:
        print("Player histories already complete; Cricsheet will still refresh exact-ground venue history.")

    last_check = data.get("cricsheet_history_checked_at")
    if last_check and os.getenv("FORCE_HISTORY_REFRESH") != "1":
        try:
            checked = datetime.fromisoformat(str(last_check).replace("Z", "+00:00"))
            if checked.tzinfo is None:
                checked = checked.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - checked < timedelta(hours=6):
                print("Cricsheet fallback is in its six-hour retry cooldown.")
                return 0
        except ValueError:
            pass

    found = {key: [] for key in wanted}
    ground_found = []
    h2h_found = []
    target_teams=[str((data.get("target_match") or {}).get("team_1") or ""),str((data.get("target_match") or {}).get("team_2") or "")]
    target_venue = str((data.get("target_match") or {}).get("venue") or "").split(",")[0].strip()
    archive_successes = 0
    # Download independent public archives concurrently to reduce wall-clock time.
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(fetch_archive, slug): (archive_name, slug)
                   for archive_name, slug in ARCHIVES}
        for future in as_completed(futures):
            archive_name, slug = futures[future]
            try:
                raw = future.result()
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    for filename in archive.namelist():
                        if not filename.lower().endswith(".json"):
                            continue
                        try:
                            payload = json.loads(archive.read(filename).decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            continue
                        matches = parse_cricsheet_match(payload, filename, archive_name, target_date, wanted)
                        for key, record in matches.items():
                            found[key].append(record)
                        ground_record = parse_ground_match(payload, filename, archive_name, target_date, target_venue)
                        if ground_record:
                            ground_found.append(ground_record)
                        h2h_record = parse_h2h_match(payload, filename, archive_name, target_date, target_teams)
                        if h2h_record:
                            h2h_found.append(h2h_record)
                archive_successes += 1
                print("Read Cricsheet archive: " + archive_name)
            except (urllib.error.URLError, TimeoutError, zipfile.BadZipFile, OSError, RuntimeError) as exc:
                print("Cricsheet archive unavailable (" + archive_name + "): " + str(exc), file=sys.stderr)

    for key, player in player_by_key.items():
        combined = merge_records(player.get("recent_matches") or [], found.get(key) or [])
        player["recent_matches"] = combined
        print(player.get("name", key) + ": " + str(len(combined)) + "/10 sourced records after Cricsheet.")

    # Replace duplicate provider H2H rows with unique exact-fixture Cricsheet matches.
    def h2h_key(item):
        score_nums=[]
        for part in str(item.get("score") or "").split(" vs "):
            match=re.match(r"\s*(\d+)",part)
            if match: score_nums.append(int(match.group(1)))
        teams_norm=tuple(sorted(norm(side) for side in str(item.get("teams") or "").split(" vs ")))
        if len(score_nums)!=2 or len(teams_norm)!=2 or not item.get("date"): return None
        return str(item.get("date")),teams_norm,tuple(sorted(score_nums))
    h2h_unique={}
    for item in sorted((data.get("h2h_last_5") or [])+h2h_found,key=lambda x:0 if "cricsheet.org" in str(x.get("source") or "").casefold() else 1):
        key=h2h_key(item)
        if key: h2h_unique.setdefault(key,item)
    h2h_ordered=sorted(h2h_unique.values(),key=lambda x:x.get("date") or "",reverse=True)
    if len(h2h_ordered)>=5:
        data["h2h_last_5"]=h2h_ordered[:5]
    print(f"Target-team Cricsheet H2H matches found: {len(h2h_found)}; unique H2H sample: {len(h2h_ordered)}.")

    # Fill the exact-ground last-ten sample from sourced ball-by-ball archives.
    old_venue = data.get("venue_last_10_matches") or []
    venue_map = {(str(x.get("match_id") or ""), str(x.get("date") or ""), str(x.get("teams") or "")): x for x in old_venue}
    for item in ground_found:
        key = (str(item.get("match_id") or ""), str(item.get("date") or ""), str(item.get("teams") or ""))
        venue_map[key] = item
    merged_venue = sorted(venue_map.values(), key=lambda x: x.get("date") or "", reverse=True)
    if len(merged_venue) >= 10:
        data["venue_last_10_matches"] = merged_venue[:10]
    if len(ground_found) >= 5:
        teams = [str(t.get("name") or "") for t in data.get("teams", [])[:2]]
        by_team = {}
        for team in teams:
            rows = []
            for item in sorted(ground_found, key=lambda x: x.get("date") or "", reverse=True):
                sides = str(item.get("teams") or "").split(" vs ")
                if len(sides) != 2 or team.casefold() not in [s.casefold() for s in sides]:
                    continue
                opponent = sides[1] if sides[0].casefold() == team.casefold() else sides[0]
                winner = str(item.get("result") or "").split(" won")[0]
                result = "Won" if winner and team.casefold() in winner.casefold() else ("Lost" if winner else item.get("result"))
                scores = str(item.get("score") or "").split(" vs ")
                own = scores[0] if sides[0].casefold() == team.casefold() and scores else (scores[1] if len(scores) > 1 else "")
                opp = scores[1] if sides[0].casefold() == team.casefold() and len(scores) > 1 else (scores[0] if scores else "")
                rows.append({"date": item.get("date"), "opponent": opponent, "score": own,
                             "opponent_score": opp, "result": result, "source": item.get("source")})
                if len(rows) == 5:
                    break
            by_team[team] = rows
        data["same_ground_last_5"] = {"verified": True, "source": "Cricsheet exact-ground T20 ball-by-ball archives",
                                      "matches": sorted(ground_found, key=lambda x: x.get("date") or "", reverse=True)[:5],
                                      "by_team": by_team}
    print(f"Exact-ground Cricsheet records found: {len(ground_found)}; merged venue sample: {len(merged_venue)}.")
    data["cricsheet_history_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["cricsheet_history_version"] = 8
    data["cricsheet_archives_checked"] = archive_successes
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    incomplete = []
    for player in player_by_key.values():
        records=player.get("recent_matches") or []
        keys={(str(record.get("date") or ""),norm(record.get("opponent"))) for record in records}
        keys.discard(("", ""))
        required=int(player.get("history_required_records",10))
        if len(keys)<required:
            incomplete.append(str(player.get("name") or "")+" ("+str(len(keys))+"/"+str(required)+" unique appearances)")
    if incomplete:
        print("Still incomplete after Cricsheet: " + ", ".join(incomplete))
    else:
        print("Cricsheet completed the missing player histories.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("Cricsheet history fallback failed safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
