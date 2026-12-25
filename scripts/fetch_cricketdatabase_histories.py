#!/usr/bin/env python3
"""Supplement gaps in verified T20/T20I player histories from Cricket Database API.

Only exact-name player resolutions are accepted. This adapter never treats missing
records as a debut or a complete short career; the strict readiness validator remains
responsible for evidence-backed career coverage.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://api.cricketdatabase.com/v1"
SOURCE_NAME = "Cricket Database API player batting and bowling logs"
UA = "Nandi-Cricket-Research/1.0"
MAX_PLAYERS = max(1, min(int(os.getenv("CRICKETDATABASE_MAX_PLAYERS", "8")), 22))


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def request_json(path, key):
    request = urllib.request.Request(
        BASE + path,
        headers={"Accept": "application/json", "Authorization": "Bearer " + key, "User-Agent": UA},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise RuntimeError("Cricket Database API key rejected (401).") from None
        if exc.code == 403:
            raise RuntimeError("Cricket Database API plan does not include this history endpoint (403).") from None
        if exc.code == 429:
            raise RuntimeError("Cricket Database API quota/rate limit reached (429).") from None
        if exc.code == 404:
            return {"data": [], "meta": {}}
        raise RuntimeError("Cricket Database API HTTP " + str(exc.code)) from None
    except (urllib.error.URLError, TimeoutError):
        raise RuntimeError("Cricket Database API connection failed.") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("Cricket Database API returned invalid JSON.") from None
    if not isinstance(payload, dict) or payload.get("error"):
        raise RuntimeError("Cricket Database API returned an error payload.")
    return payload


def rows(payload):
    data = payload.get("data")
    return data if isinstance(data, list) else []


def resolve_player(name, key):
    query = urllib.parse.urlencode({"q": name, "gender": "male", "limit": 100})
    candidates = rows(request_json("/players?" + query, key))
    exact = [item for item in candidates if norm(item.get("name")) == norm(name)]
    if len(exact) != 1:
        # Avoid selecting a homonym or a truncated/initial-based name match.
        return None
    player_id = str(exact[0].get("player") or "").strip()
    return player_id if re.fullmatch(r"[a-z0-9-]+", player_id) else None


def fetch_log(player_id, endpoint, fmt, key):
    query = urllib.parse.urlencode({"format": fmt, "limit": 100, "page": 1})
    return rows(request_json(f"/players/{urllib.parse.quote(player_id, safe='')}/{endpoint}?" + query, key))


def to_overs_balls(value):
    raw = str(value or "0").strip()
    if "." in raw:
        whole, balls = raw.split(".", 1)
        try:
            return int(whole) * 6 + int(balls[:1])
        except ValueError:
            return 0
    try:
        return int(raw) * 6
    except ValueError:
        return 0


def overs_text(balls):
    return str(balls // 6) + (("." + str(balls % 6)) if balls % 6 else "")


def collect_player(player, key, before_date):
    player_id = resolve_player(str(player.get("name") or ""), key)
    if not player_id:
        print("Cricket Database API exact player identity unresolved: " + str(player.get("name") or "unknown"))
        return []
    merged = {}
    for fmt in ("t20", "t20i"):
        batting_url = BASE + "/players/" + player_id + "/innings?format=" + fmt
        bowling_url = BASE + "/players/" + player_id + "/bowling?format=" + fmt
        bat_rows = fetch_log(player_id, "innings", fmt, key)
        bowl_rows = fetch_log(player_id, "bowling", fmt, key)
        for row in bat_rows:
            date = str(row.get("date") or "")
            match_id = str(row.get("match") or "")
            if not date or date >= before_date or not match_id:
                continue
            k = (date, match_id, fmt)
            rec = merged.setdefault(k, {
                "date": date, "opponent": str(row.get("opponent") or "Unknown"),
                "competition": "Cricket Database API archive", "venue": "Not supplied by player log",
                "format": fmt.upper(), "gender": "male", "match_id": "cricketdatabase:" + match_id,
                "source": batting_url, "source_name": SOURCE_NAME, "sources": [batting_url, bowling_url],
                "batting": {"runs": 0, "balls": 0, "fours": 0, "sixes": 0, "status": "recorded"},
                "bowling": {"status": "did_not_bowl"},
            })
            rec["batting"]["runs"] += int(row.get("runs") or 0)
            rec["batting"]["balls"] += int(row.get("balls") or 0)
            rec["batting"]["fours"] += int(row.get("fours") or 0)
            rec["batting"]["sixes"] += int(row.get("sixes") or 0)
            rec["batting"]["status"] = "out" if row.get("out") else "not_out"
        for row in bowl_rows:
            date = str(row.get("date") or "")
            match_id = str(row.get("match") or "")
            if not date or date >= before_date or not match_id:
                continue
            k = (date, match_id, fmt)
            rec = merged.setdefault(k, {
                "date": date, "opponent": str(row.get("opponent") or "Unknown"),
                "competition": "Cricket Database API archive", "venue": "Not supplied by player log",
                "format": fmt.upper(), "gender": "male", "match_id": "cricketdatabase:" + match_id,
                "source": bowling_url, "source_name": SOURCE_NAME, "sources": [batting_url, bowling_url],
                "batting": {"status": "did_not_bat"},
                "bowling": {"overs": "0", "maidens": 0, "runs": 0, "wickets": 0, "status": "recorded"},
            })
            bowling = rec["bowling"]
            balls = to_overs_balls(bowling.get("overs")) + to_overs_balls(row.get("overs"))
            bowling.update({
                "overs": overs_text(balls),
                "maidens": int(bowling.get("maidens") or 0) + int(row.get("maidens") or 0),
                "runs": int(bowling.get("runs") or 0) + int(row.get("runs") or 0),
                "wickets": int(bowling.get("wickets") or 0) + int(row.get("wickets") or 0),
                "status": "recorded",
            })
    return list(merged.values())


def record_key(row):
    return (str(row.get("date") or ""), norm(row.get("opponent")), str(row.get("format") or "").upper(), str(row.get("match_id") or ""))


def main():
    key = os.getenv("CRICKETDATABASE_API_KEY", "").strip()
    if not key:
        print("CRICKETDATABASE_API_KEY is not configured; this supplementary source is skipped.")
        return 0
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    target_date = str(match.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date) or str(match.get("format") or "").upper() not in {"T20", "T20I"}:
        print("Cricket Database API history adapter skipped: unsupported fixture format/date.")
        return 0
    gender = str(match.get("gender") or "male").casefold()
    if gender not in {"male", "men", "man"}:
        print("Cricket Database API adapter currently limits its player lookup to men's T20/T20I.")
        return 0
    changed = 0
    processed = 0
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            old = player.get("recent_matches") or []
            if len(old) >= 10:
                continue
            if processed >= MAX_PLAYERS:
                break
            processed += 1
            try:
                fresh = collect_player(player, key, target_date)
            except Exception as exc:
                print("Cricket Database API failed for " + str(player.get("name") or "unknown") + ": " + str(exc))
                continue
            joined = {}
            for row in fresh + old:
                k = record_key(row)
                if k not in joined or row in old:
                    joined[k] = row
            ordered = sorted(joined.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:10]
            player["recent_matches"] = ordered
            player["history_required_records"] = 10
            player["history_target_records"] = 10
            player["history_verified_records"] = min(10, len(ordered))
            player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
            checked = list(player.get("history_sources_checked") or [])
            if SOURCE_NAME not in checked:
                checked.append(SOURCE_NAME)
            player["history_sources_checked"] = checked
            player["history_status"] = "complete_last_10" if len(ordered) >= 10 else ("partial_verified_history" if ordered else "no_verified_records_in_checked_sources")
            player["history_coverage_note"] = "Cricket Database API supplemented match-level batting and bowling logs; short/empty coverage remains subject to independent career audit."
            changed += 1
            print(str(player.get("name") or "unknown") + ": merged " + str(len(ordered)) + " match records.")
    if changed:
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Cricket Database API history adapter processed " + str(processed) + " players; updated " + str(changed) + ".")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("Cricket Database API adapter stopped safely: " + str(exc), file=sys.stderr)
        sys.exit(0)
