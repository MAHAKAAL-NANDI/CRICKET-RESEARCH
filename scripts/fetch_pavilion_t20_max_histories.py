#!/usr/bin/env python3
"""Supplement published-squad histories with Toombul's official Pavilion T20 Max archive."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/research.json"
BASE = "https://pavilion-cricket.com/api/public/clubs/tdcc/app/club"
SITE = "https://pavilion-cricket.com/tdcc/archive"


def norm(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).split())


def slug(value):
    return "-".join(norm(value).split())


def get_json(path):
    url = BASE + path
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, url
        raise
    if not isinstance(payload, (dict, list)):
        raise RuntimeError("Pavilion returned an unexpected response for " + url)
    return payload, url


def t20_max_row(row):
    return (
        str(row.get("matchType") or "").casefold() == "t20"
        and "t20 max" in str(row.get("grade") or "").casefold()
        and "women" not in str(row.get("grade") or "").casefold()
        and bool(row.get("matchId"))
    )


def parse_scorecard(card, player_id, player_name):
    header = card.get("header") or {}
    if str(header.get("matchType") or "").casefold() != "t20":
        return None
    if "t20 max" not in str(header.get("grade") or "").casefold():
        return None
    if "women" in str(header.get("grade") or "").casefold():
        return None
    match_id = str(header.get("matchId") or "")
    match_date = str(header.get("date") or "")[:10]
    lineups = card.get("lineups") or []
    player_team = None
    for team in lineups:
        if any(str(p.get("playerId") or "") == str(player_id) for p in team.get("players") or []):
            player_team = team
            break
    if not match_id or not match_date or player_team is None:
        return None
    opponent = next((str(team.get("teamName") or "") for team in lineups
                     if team.get("teamId") != player_team.get("teamId")), "")
    if not opponent:
        return None

    batting = None
    bowling = None
    was_listed_dnb = False
    for innings in card.get("innings") or []:
        for row in innings.get("batting") or []:
            if str(row.get("playerId") or "") == str(player_id):
                batting = {
                    "runs": row.get("runs"),
                    "balls": row.get("balls"),
                    "fours": row.get("fours"),
                    "sixes": row.get("sixes"),
                    "strike_rate": row.get("strikeRate"),
                    "dismissal": str(row.get("dismissalText") or ("not out" if row.get("notOut") else "")),
                }
        for row in innings.get("didNotBat") or []:
            if str(row.get("playerId") or "") == str(player_id):
                was_listed_dnb = True
        for row in innings.get("bowling") or []:
            if str(row.get("playerId") or "") == str(player_id):
                bowling = {
                    "overs": str(row.get("overs") or ""),
                    "maidens": row.get("maidens"),
                    "runs": row.get("runs"),
                    "wickets": row.get("wickets"),
                    "economy": row.get("economy"),
                }
    if batting is None:
        if not was_listed_dnb:
            return None
        batting = {"status": "did_not_bat"}
    if bowling is None:
        bowling = {"status": "did_not_bowl"}
    source = SITE + "/matches/" + match_id
    return {
        "date": match_date,
        "opponent": opponent,
        "competition": str(header.get("grade") or "KFC T20 Max - Men"),
        "venue": str(header.get("venue") or ""),
        "format": "T20",
        "source": source,
        "sources": [source],
        "source_name": "Pavilion Toombul official club archive scorecard",
        "match_id": "pavilion_tdcc_" + match_id,
        "batting": batting,
        "bowling": bowling,
    }


def merge_history(player, incoming):
    rows = list(player.get("recent_matches") or [])
    for fresh in incoming:
        match_id = str(fresh.get("match_id") or "")
        old = next((row for row in rows if str(row.get("match_id") or "") == match_id), None)
        if old is None:
            old = next((row for row in rows if str(row.get("date") or "") == str(fresh.get("date") or "")
                        and norm(row.get("opponent")) == norm(fresh.get("opponent"))), None)
        if old is None:
            rows.append(fresh)
            continue
        sources = old.setdefault("sources", [])
        for source in list(fresh.get("sources") or []) + [fresh.get("source")]:
            if source and source not in sources:
                sources.append(source)
        for field in ("opponent", "competition", "venue", "format", "source", "source_name", "match_id"):
            if not old.get(field) and fresh.get(field):
                old[field] = fresh[field]
        for field in ("batting", "bowling"):
            current = dict(old.get(field) or {})
            new = fresh.get(field) or {}
            if current.get("status") and new and not new.get("status"):
                old[field] = dict(new)
            else:
                for key, value in new.items():
                    if value not in (None, "") and current.get(key) in (None, ""):
                        current[key] = value
                old[field] = current
    unique = {}
    for row in rows:
        key = str(row.get("match_id") or "") or (
            str(row.get("date") or ""), norm(row.get("opponent"))
        )
        unique.setdefault(key, row)
    player["recent_matches"] = sorted(unique.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:10]


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "")
    if not target_date:
        raise SystemExit("Target fixture date missing.")
    players = [p for team in data.get("teams", [])[:2] for p in team.get("players", []) if p.get("name")]
    found_count = {}
    skipped = []
    for player in players:
        player_slug = slug(player["name"])
        address, address_url = get_json("/archive-address?kind=players&key=" + urllib.parse.quote(player_slug))
        if not isinstance(address, dict) or not address.get("id"):
            skipped.append(player["name"])
            continue
        player_id = str(address["id"])
        batting_history, batting_url = get_json("/stats/player/" + player_id + "/batting-history")
        bowling_history, bowling_url = get_json("/stats/player/" + player_id + "/bowling-history")
        batting_rows = [row for row in (batting_history or {}).get("matches", []) if t20_max_row(row)]
        bowling_rows = [row for row in (bowling_history or {}).get("matches", []) if t20_max_row(row)]
        match_ids = sorted({str(row["matchId"]) for row in batting_rows + bowling_rows})
        if not match_ids:
            skipped.append(player["name"])
            continue
        cards = {}
        failures = []
        def fetch_card(mid):
            return mid, get_json("/match/" + mid + "/centre")[0]
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = {pool.submit(fetch_card, mid): mid for mid in match_ids}
            for future in as_completed(jobs):
                try:
                    mid, card = future.result()
                    if isinstance(card, dict):
                        cards[mid] = card
                except Exception as exc:
                    failures.append(str(jobs[future]) + ": " + str(exc)[:120])
        incoming = []
        for mid, card in cards.items():
            row = parse_scorecard(card, player_id, player["name"])
            if row and row["date"] < target_date:
                incoming.append(row)
        merge_history(player, sorted(incoming, key=lambda row: row["date"], reverse=True))
        found_count[player["name"]] = len(incoming)
        player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
        sources = list(player.get("history_sources_checked") or [])
        if "Pavilion Toombul official club archive" not in sources:
            sources.append("Pavilion Toombul official club archive")
        player["history_sources_checked"] = sources
        player["history_verified_records"] = sum(
            1 for row in player.get("recent_matches") or []
            if row.get("match_id") and str(row.get("source") or "").startswith("https://")
            and isinstance(row.get("batting"), dict) and row.get("batting")
            and isinstance(row.get("bowling"), dict) and row.get("bowling")
        )
        player["history_status"] = (
            "complete_last_10" if player["history_verified_records"] >= 10
            else "partial_verified_history" if player["history_verified_records"]
            else "no_verified_records_in_checked_sources"
        )
        player.setdefault("history_sources_checked_urls", []).extend(
            url for url in (address_url, batting_url, bowling_url) if url
            and url not in player.get("history_sources_checked_urls", [])
        )
    checked = datetime.now(timezone.utc).isoformat()
    data["pavilion_t20_max_checked_at"] = checked
    data["pavilion_t20_max_target_key"] = "|".join(str(target.get(k) or "") for k in ("team_1", "team_2", "date"))
    data.setdefault("sections_refresh_source", {})["pavilion_t20_max"] = {
        "source": "Pavilion Toombul official club archive",
        "checked_at": checked,
        "players_matched": len(found_count),
        "player_match_counts": found_count,
        "players_not_found_in_archive": skipped,
        "scorecard_source_template": BASE + "/match/{matchId}/centre",
        "archive_player_lookup": BASE + "/archive-address?kind=players&key={slug}",
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for player, count in found_count.items():
        print(player + ": " + str(count) + " verified men's T20 Max scorecards recovered.")
    print("Pavilion Toombul archive matched " + str(len(found_count)) + " squad players; " + str(len(skipped)) + " not found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
