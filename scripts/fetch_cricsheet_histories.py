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
    ("International League T20", "ilt_json.zip"),
    ("The Hundred", "hnd_json.zip"),
    ("County Championship", "cch_json.zip"),
    ("One-Day Cup", "rlc_json.zip"),
    ("T20 Blast", "ntb_json.zip"),
    ("Pakistan Super League", "psl_json.zip"),
    ("Big Bash League", "bbl_json.zip"),
    ("Bangladesh Premier League", "bpl_json.zip"),
    ("Caribbean Premier League", "cpl_json.zip"),
    ("CSA T20 Challenge", "ctc_json.zip"),
    ("Indian Premier League", "ipl_json.zip"),
    ("Lanka Premier League", "lpl_json.zip"),
    ("Major League Cricket", "mlc_json.zip"),
    ("SA20", "sat_json.zip"),
    ("Nepal Premier League", "npl_json.zip"),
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


def overs_text(legal_balls):
    return str(legal_balls // 6) + "." + str(legal_balls % 6)


def parse_cricsheet_match(payload, filename, archive_name, target_date, wanted):
    info = payload.get("info") or {}
    dates = info.get("dates") or []
    date = str(dates[0]) if dates else ""
    if not date or date >= target_date:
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

                    if norm(batter) == wanted_key:
                        has_batted = True
                        batting["runs"] += batter_runs
                        if "wides" not in extras:
                            batting["balls"] += 1
                        if not delivery.get("non_boundary"):
                            if batter_runs == 4:
                                batting["fours"] += 1
                            elif batter_runs == 6:
                                batting["sixes"] += 1

                    if norm(bowler) == wanted_key:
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
                        if norm(dismissed) == wanted_key:
                            has_batted = True
                            batting["dismissal"] = wicket.get("kind") or "Out"
                        if norm(bowler) == wanted_key and kind in BOWLER_CREDITED and kind not in NON_BOWLER_WICKETS:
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


def fetch_archive(slug):
    url = BASE_URL + slug
    request = urllib.request.Request(url, headers={"User-Agent": "NandiCricketResearch/1.0"})
    with urllib.request.urlopen(request, timeout=180) as response:
        return response.read()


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
                if not current.get(field) and record.get(field):
                    current[field] = record[field]
        else:
            by_date[key] = record
    return sorted(by_date.values(), key=lambda item: item.get("date") or "", reverse=True)[:10]


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target_date = str((data.get("target_match") or {}).get("date") or "")
    if not target_date:
        raise SystemExit("Target match date is missing.")

    wanted = {}
    player_by_key = {}
    for team in data.get("teams", [])[:2]:
        for player in team.get("players", []):
            name = str(player.get("name") or "").strip()
            if name and len(player.get("recent_matches") or []) < 10:
                key = norm(name)
                wanted[key] = name
                player_by_key[key] = player

    if not wanted:
        print("Cricsheet fallback not needed: every player already has ten sourced records.")
        return 0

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
    archive_successes = 0
    # Download independent public archives concurrently to reduce wall-clock time.
    with ThreadPoolExecutor(max_workers=6) as pool:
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
                archive_successes += 1
                print("Read Cricsheet archive: " + archive_name)
            except (urllib.error.URLError, TimeoutError, zipfile.BadZipFile, OSError) as exc:
                print("Cricsheet archive unavailable (" + archive_name + "): " + str(exc), file=sys.stderr)

    for key, player in player_by_key.items():
        combined = merge_records(player.get("recent_matches") or [], found.get(key) or [])
        player["recent_matches"] = combined
        print(player.get("name", key) + ": " + str(len(combined)) + "/10 sourced records after Cricsheet.")

    data["cricsheet_history_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["cricsheet_archives_checked"] = archive_successes
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    incomplete = [
        str(player.get("name") or "")
        for player in player_by_key.values()
        if len(player.get("recent_matches") or []) < 10
    ]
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
