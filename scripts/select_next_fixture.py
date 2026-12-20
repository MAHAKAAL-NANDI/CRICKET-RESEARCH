#!/usr/bin/env python3
"""Select the next future fixture from Cricket Australia's public match-centre feed.

This is an official-source schedule adapter, not a universal world-cricket feed.
Unknown or incomplete fixture records are rejected; no static fallback is used.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://apiv2.cricket.com.au/web"
SCHEDULE_SOURCE = BASE + "/fixtures"
# Official KFC BBL|16 season feed for 2026-27.
BBL_COMPETITION_IDS = {"2026": ("4691",), "2027": ("4691",)}
IST = ZoneInfo("Asia/Kolkata")

def norm_team(value):
    value = re.sub(r"\s+men$", "", str(value or "").strip(), flags=re.I)
    return re.sub(r"[^a-z0-9]+", "", value.casefold())

FIXTURE_SCOPED_KEYS = (
    "teams", "published_squads", "team_last_5", "team_last_5_checked_at", "team_last_5_source",
    "venue_last_10_matches", "venue_last_10_source", "same_ground_last_5",
    "same_ground_last_5_source", "h2h_last_5", "ground_stats",
    "official_playing_xi", "squad_source", "research_refresh",
    "sections_refresh_source", "player_history_sources",
    "cricsheet_history_checked_at", "cricsheet_archives_checked",
    "cricket_australia_player_history_checked_at",
    "cricket_australia_player_history_target_key",
    "espncricinfo_direct_checked_at", "espncricinfo_direct_success_count",
    "espncricinfo_direct_failures", "fenstats_venue_checked_at",
    "fenstats_venue_status", "fenstats_venue_version",
    "tigzig_odi_checked_at", "tigzig_odi_records_added",
    "tigzig_odi_version", "venue_last_10_dedup_note",
)

def fetch_json(path, params=None):
    query = dict(params or {})
    query.update({"jsconfig": "eccn:true", "format": "json"})
    url = BASE + path + "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; CricketResearch/1.0)",
                 "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=35) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("responseError"):
        raise RuntimeError("Cricket Australia returned an invalid schedule response.")
    return payload, url

def parse_utc(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None

def candidates_from_feed(payload, now):
    rows = payload.get("fixtures")
    if not isinstance(rows, list):
        return []
    found = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        fixture_id = str(row.get("id") or "").strip()
        start = parse_utc(row.get("startDateTime"))
        game_type = str(row.get("gameType") or "").casefold()
        if (not fixture_id or start is None or start <= now
                or "t20" not in game_type
                or row.get("isCompleted") is True
                or row.get("isLive") is True
                or row.get("isInProgress") is True
                or row.get("isPublished") is not True):
            continue
        found[fixture_id] = (start, row)
    return sorted(found.values(), key=lambda item: (item[0], str(item[1].get("id"))))

def normalize_detail(fixture, detail, schedule_url):
    match = detail.get("fixture") if isinstance(detail.get("fixture"), dict) else detail
    home = detail.get("homeTeam") or match.get("homeTeam") or {}
    away = detail.get("awayTeam") or match.get("awayTeam") or {}
    venue = detail.get("venue") or match.get("venue") or {}
    competition = match.get("competition") or {}
    team_a = str(home.get("name") or home.get("nameOverride") or "").strip()
    team_b = str(away.get("name") or away.get("nameOverride") or "").strip()
    venue_name = str(venue.get("name") or match.get("overrideVenueName") or "").strip()
    start = parse_utc(fixture.get("startDateTime") or match.get("startDateTime"))
    fixture_id = str(fixture.get("id") or match.get("id") or "").strip()
    competition_name = str(competition.get("name") or
                           (match.get("tour") or {}).get("name") or
                           match.get("competitionName") or "").strip()
    raw_game_type = str(match.get("gameType") or "").strip()
    folded_game_type = raw_game_type.casefold()
    if "t20" in folded_game_type:
        game_type = "T20"
    elif "one-day" in folded_game_type or "odi" in folded_game_type:
        game_type = "ODI"
    elif "test" in folded_game_type:
        game_type = "Test"
    else:
        game_type = raw_game_type
    if not (fixture_id and start and team_a and team_b and team_a.casefold() != team_b.casefold()
            and venue_name and competition_name and game_type):
        return None
    local_start = start.astimezone(IST)
    return {
        "team_1": team_a,
        "team_2": team_b,
        "date": local_start.strftime("%Y-%m-%d"),
        "time": local_start.strftime("%H:%M") + " IST",
        "start_utc": start.isoformat().replace("+00:00", "Z"),
        "venue": venue_name + (", " + str(venue.get("city") or "").strip()
                               if venue.get("city") else ""),
        "venue_id": venue.get("id") or match.get("venueId"),
        "home_team_id": home.get("id") or match.get("homeTeamId"),
        "away_team_id": away.get("id") or match.get("awayTeamId"),
        "competition": competition_name + ((" — " + str(match.get("name")).strip())
                                             if match.get("name") else ""),
        "format": game_type,
        "cricket_australia_fixture_id": fixture_id,
        "cricket_australia_match_url": "https://www.cricket.com.au/matches/CA:" + fixture_id,
        "sources": [schedule_url, "https://www.cricket.com.au/matches",
                    "https://apiv2.cricket.com.au/web/views/scorecard?fixtureId=" + fixture_id],
        "schedule_source": "Cricket Australia official match-centre fixtures feed",
        "schedule_source_scope": "Cricket Australia match-centre coverage; not a complete global cricket calendar",
        "schedule_checked_at": datetime.now(timezone.utc).isoformat(),
    }

def choose_fixture(feed_payload, now, detail_loader):
    candidates = candidates_from_feed(feed_payload, now)
    for _, fixture in candidates[:30]:
        detail = detail_loader(str(fixture["id"]))
        normalized = normalize_detail(fixture, detail, SCHEDULE_SOURCE)
        if normalized:
            return normalized
    raise RuntimeError("No fully identified future fixture was returned by the official Cricket Australia schedule feed.")

def load_manual_target(now):
    path = ROOT / "fixtures" / "manual_target.json"
    if not path.exists():
        return None
    item = json.loads(path.read_text(encoding="utf-8"))
    start = parse_utc(item.get("start_utc"))
    teams = [str(item.get("team_1") or "").strip(), str(item.get("team_2") or "").strip()]
    sources = item.get("sources") or []
    roster_urls = item.get("team_1_roster_url"), item.get("team_2_roster_url")
    roster_map = item.get("ilt20_rosters") or {}
    roster_a = roster_map.get(teams[0]) or []
    roster_b = roster_map.get(teams[1]) or []
    h2h_records = item.get("ilt20_h2h_records") or []
    expected_pair = {norm_team(teams[0]), norm_team(teams[1])}
    for row in h2h_records:
        sides = [str(x).strip() for x in str(row.get("teams") or "").split(" vs ")]
        if (len(sides) != 2 or {norm_team(x) for x in sides} != expected_pair
                or not str(row.get("source") or "").startswith(("https://www.ilt20.ae/","https://www.cricbuzz.com/"))
                or not all(row.get(k) for k in ("date","score","result","venue","match_id"))):
            raise RuntimeError("Manual ILT20 H2H record failed exact-team or source validation.")
    if (start is None or start <= now or not all(teams) or teams[0].casefold() == teams[1].casefold()
            or not str(item.get("fixture_id") or "").strip()
            or not str(item.get("venue") or "").strip()
            or not str(item.get("competition") or "").strip()
            or not str(item.get("match_url") or "").startswith("https://www.ilt20.ae/")
            or not str(item.get("ilt20_squad_source_url") or "").startswith("https://www.ilt20.ae/news/")
            or len(sources) < 3 or any(not str(url).startswith(("https://www.ilt20.ae/","https://www.cricbuzz.com/live-cricket-scorecard/")) for url in sources)
            or any(not str(url or "").startswith("https://www.ilt20.ae/team/") for url in roster_urls)
            or not (11 <= len(roster_a) <= 30 and 11 <= len(roster_b) <= 30)
            or len({str(x).strip().casefold() for x in roster_a}) != len(roster_a)
            or len({str(x).strip().casefold() for x in roster_b}) != len(roster_b)
            or not str(item.get("roster_checked_at_utc") or "").strip()
            or len(h2h_records) < 5
            or len({str(row.get("match_id")) for row in h2h_records}) != len(h2h_records)):
        raise RuntimeError("Manual fixture override failed identity, source, or future-start validation.")
    local_start = start.astimezone(IST)
    if item.get("date") != local_start.strftime("%Y-%m-%d") or item.get("time") != local_start.strftime("%H:%M") + " IST":
        raise RuntimeError("Manual fixture date/time does not match its UTC start.")
    return {
        "team_1": teams[0], "team_2": teams[1], "date": item["date"], "time": item["time"],
        "start_utc": start.isoformat().replace("+00:00", "Z"), "venue": item["venue"],
        "competition": item["competition"], "format": item.get("format") or "T20",
        "fixture_id": item["fixture_id"], "ilt20_match_url": item["match_url"],
        "ilt20_roster_urls": list(roster_urls), "ilt20_rosters": {teams[0]: roster_a, teams[1]: roster_b},
        "ilt20_squad_source_url": str(item.get("ilt20_squad_source_url") or ""),
        "ilt20_match_centre_id": str(item.get("ilt20_match_centre_id") or ""),
        "ilt20_opponent_confirmation_source": str(item.get("ilt20_opponent_confirmation_source") or ""),
        "ilt20_h2h_records": sorted(h2h_records,key=lambda row: row.get("date") or "",reverse=True)[:5],
        "roster_checked_at_utc": item["roster_checked_at_utc"],
        "sources": sources, "schedule_source": item["schedule_source"],
        "schedule_source_scope": item["schedule_source_scope"],
        "schedule_checked_at": datetime.now(timezone.utc).isoformat(),
    }

def main():
    now = datetime.now(timezone.utc)
    selected = load_manual_target(now)
    if selected is None:
        all_candidates = {}
        feed_urls = []
        for year in (now.year, now.year + 1):
            payload, url = fetch_json("/fixtures", {"year": year, "isCompleted": "false", "limit": 500})
            feed_urls.append(url)
            for start_time, row in candidates_from_feed(payload, now):
                all_candidates[str(row["id"])] = (start_time, row)
            for competition_id in BBL_COMPETITION_IDS.get(str(year), ()):
                payload, url = fetch_json("/fixtures", {
                    "competitionId": competition_id, "isCompleted": "false", "limit": 500
                })
                feed_urls.append(url)
                for start_time, row in candidates_from_feed(payload, now):
                    all_candidates[str(row["id"])] = (start_time, row)
        combined = {"fixtures": [item[1] for item in sorted(all_candidates.values(), key=lambda x: x[0])]}
        if not combined["fixtures"]:
            raise RuntimeError("Official Cricket Australia feed returned no future fixtures.")

        def load_detail(fixture_id):
            payload, _ = fetch_json("/views/scorecard", {"fixtureId": fixture_id})
            return payload

        selected = choose_fixture(combined, now, load_detail)
        selected["sources"][0:1] = feed_urls

    data = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {}
    previous = data.get("target_match") or {}
    previous_key = "|".join(str(previous.get(k) or "") for k in ("team_1", "team_2", "date"))
    new_key = "|".join(str(selected.get(k) or "") for k in ("team_1", "team_2", "date"))
    if previous_key != new_key:
        for key in FIXTURE_SCOPED_KEYS:
            data.pop(key, None)
        data["live_state"] = {"dismissed_players": [], "source": None,
                              "last_updated": datetime.now(timezone.utc).isoformat()}
        print("Fixture changed; cleared all fixture-dependent research and XI/squad state.")
    data["target_match"] = selected
    data["selected_fixture"] = {
        "fixture_key": new_key,
        "fixture_id": selected.get("cricket_australia_fixture_id") or selected.get("fixture_id"),
        "source": selected["schedule_source"],
        "source_urls": selected["sources"],
        "checked_at": selected["schedule_checked_at"],
    }
    DATA.parent.mkdir(parents=True, exist_ok=True)
    temporary = DATA.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(DATA)
    print("Selected next future fixture: " + selected["team_1"] + " v " + selected["team_2"])
    print("Start: " + selected["date"] + " " + selected["time"] + " (" + selected["start_utc"] + ")")
    print("Source: " + "; ".join(selected["sources"]))

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Fixture selection blocked: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
