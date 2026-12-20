#!/usr/bin/env python3
"""Collect the latest 10 completed T20 scorecards at the target venue from Cricket Australia.

The sample is venue-wide (any teams), strictly before the target fixture. It also
builds each target team's last-five appearances at that ground when available.
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://apiv2.cricket.com.au/web"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

def norm(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).split())

def norm_team(value):
    value = str(value or "").strip()
    # Men is the default/unsuffixed CA team label; Women must remain distinct.
    if re.search(r"\s+women$", value, flags=re.I):
        return norm(value)
    return norm(re.sub(r"\s+men$", "", value, flags=re.I))

def get_json(path, params=None):
    query = dict(params or {})
    query.update({"jsconfig": "eccn:true", "format": "json"})
    url = BASE + path + "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=40) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("responseError"):
        raise RuntimeError("Cricket Australia returned an invalid venue response.")
    return payload, url

def parse_date(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date().isoformat()
    except (TypeError, ValueError):
        return ""

def scorecard_record(fixture, card, target_date, venue_id, venue_name):
    match = card.get("fixture") if isinstance(card.get("fixture"), dict) else card
    if str(match.get("id") or fixture.get("id") or "") != str(fixture.get("id") or ""):
        return None
    date = parse_date(fixture.get("startDateTime") or match.get("startDateTime"))
    if not date or date >= target_date or fixture.get("isCompleted") is not True:
        return None
    actual_venue = card.get("venue") or match.get("venue") or {}
    actual_venue_id = str(actual_venue.get("id") or match.get("venueId") or "")
    if venue_id and actual_venue_id and actual_venue_id != str(venue_id):
        return None
    actual_venue_name = str(actual_venue.get("name") or "").strip()
    if not actual_venue_name or norm(actual_venue_name) != norm(venue_name.split(",")[0]):
        return None
    home = card.get("homeTeam") or match.get("homeTeam") or {}
    away = card.get("awayTeam") or match.get("awayTeam") or {}
    names = {
        str(home.get("id") or match.get("homeTeamId") or ""): str(home.get("name") or home.get("nameOverride") or ""),
        str(away.get("id") or match.get("awayTeamId") or ""): str(away.get("name") or away.get("nameOverride") or ""),
    }
    innings = sorted(match.get("innings") or [], key=lambda x: int(x.get("inningNumber") or 0))
    innings = [item for item in innings if str(item.get("battingTeamId") or "") in names][:2]
    if len(innings) != 2:
        return None
    score_rows = []
    team_rows = []
    for inning in innings:
        team_id = str(inning.get("battingTeamId") or "")
        team_name = names.get(team_id, "")
        runs = inning.get("runsScored")
        if runs is None:
            runs = inning.get("totalRuns")
        wickets = inning.get("numberOfWicketsFallen")
        if wickets is None:
            wickets = inning.get("wicketsLost")
        overs = str(inning.get("oversBowled") or "")
        if not team_name or runs is None or wickets is None or not overs:
            return None
        team_rows.append(team_name)
        score_rows.append(f"{int(runs)}/{int(wickets)} ({overs})")
    if norm_team(team_rows[0]) == norm_team(team_rows[1]):
        return None
    result_text = str(fixture.get("resultText") or match.get("resultText") or "").strip()
    winner = ""
    if home.get("isMatchWinner"):
        winner = str(home.get("name") or "")
    elif away.get("isMatchWinner"):
        winner = str(away.get("name") or "")
    if winner:
        margin = re.search(r"\bby\s+(\d+)\s+(wickets?|runs?)\b", result_text, flags=re.I)
        if margin:
            result = f"{winner} won by {margin.group(1)} {margin.group(2).lower()}"
        else:
            result = result_text.replace(" win ", " won ").replace(" wins ", " won ")
    else:
        result = result_text or "No result"
    fixture_id = str(fixture.get("id") or match.get("id") or "")
    if not fixture_id:
        return None
    return {
        "date": date,
        "teams": team_rows[0] + " vs " + team_rows[1],
        "score": score_rows[0] + " vs " + score_rows[1],
        "result": result,
        "venue": actual_venue_name,
        "format": "T20",
        "competition": str((match.get("competition") or {}).get("name") or (match.get("tour") or {}).get("name") or ""),
        "source": BASE + "/views/scorecard?fixtureId=" + urllib.parse.quote(fixture_id),
        "match_id": "ca_fixture_" + fixture_id,
        "source_name": "Cricket Australia official scorecard",
    }

def venue_metrics(records):
    first, second, chases, defences = [], [], [], []
    for item in records:
        scores = re.split(r"\s+vs\s+", str(item.get("score") or ""), maxsplit=1, flags=re.I)
        if len(scores) != 2:
            continue
        values = []
        for score in scores:
            match = re.match(r"\s*(\d+)", score)
            if match:
                values.append(int(match.group(1)))
        if len(values) != 2:
            continue
        first.append(values[0])
        second.append(values[1])
        teams = re.split(r"\s+vs\s+", str(item.get("teams") or ""), maxsplit=1, flags=re.I)
        result = str(item.get("result") or "")
        if len(teams) != 2 or " won by " not in result:
            continue
        winner = result.split(" won by ", 1)[0].strip()
        winner_index = next((i for i, name in enumerate(teams) if norm_team(name) == norm_team(winner)), None)
        if winner_index is None:
            continue
        if "wicket" in result.casefold():
            chases.append(values[winner_index])
        elif "run" in result.casefold():
            defences.append(values[winner_index])
    if len(first) != len(records) or not records:
        return {}
    return {
        "sample_count": len(records),
        "sample_description": "10 most recent completed T20 matches at target venue, any teams, before target match",
        "average_first_innings": round(sum(first) / len(first), 2),
        "average_second_innings": round(sum(second) / len(second), 2),
        "highest_innings_score": max(first + second),
        "lowest_innings_score": min(first + second),
        "highest_successful_chase": max(chases) if chases else None,
        "lowest_successful_defence": min(defences) if defences else None,
    }

def build_same_ground(records, target_teams):
    by_team = {}
    for target in target_teams:
        rows = []
        for item in records:
            sides = re.split(r"\s+vs\s+", str(item.get("teams") or ""), maxsplit=1, flags=re.I)
            scores = re.split(r"\s+vs\s+", str(item.get("score") or ""), maxsplit=1, flags=re.I)
            if len(sides) != 2 or len(scores) != 2:
                continue
            idx = next((i for i, side in enumerate(sides) if norm_team(side) == norm_team(target)), None)
            if idx is None:
                continue
            opponent = sides[1 - idx]
            winner = str(item.get("result") or "").split(" won by ", 1)[0].strip()
            result = "Won" if winner and norm_team(winner) == norm_team(target) else ("Lost" if winner else str(item.get("result") or "No result"))
            rows.append({
                "date": item.get("date"), "opponent": opponent,
                "score": scores[idx], "opponent_score": scores[1 - idx],
                "result": result, "source": item.get("source"),
            })
            if len(rows) == 5:
                break
        by_team[target] = rows
    return {
        "verified": len(records) >= 5,
        "source": "Cricket Australia official match-centre scorecards",
        "matches": records[:5],
        "by_team": by_team,
        "by_team_checked": True,
        "by_team_source": "Cricket Australia official venue fixture feed and exact team identities",
        "by_team_match_counts": {team: len(rows) for team, rows in by_team.items()},
    }

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    venue_id = str(target.get("venue_id") or "")
    venue_name = str(target.get("venue") or "")
    target_date = str(target.get("date") or "")
    teams = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    if not venue_id or not venue_name or not target_date or not all(teams):
        raise RuntimeError("Target fixture is missing exact venue ID, venue name, date or teams.")
    payload, feed_url = get_json("/fixtures", {"venueId": venue_id, "isCompleted": "true", "limit": 500})
    fixtures = []
    for fixture in payload.get("fixtures") or []:
        game_type = str(fixture.get("gameType") or "").casefold()
        date = parse_date(fixture.get("startDateTime"))
        if fixture.get("isCompleted") is True and "t20" in game_type and date and date < target_date:
            fixtures.append(fixture)
    fixtures.sort(key=lambda x: str(x.get("startDateTime") or ""), reverse=True)
    found = []
    def fetch_one(fixture):
        card, _ = get_json("/views/scorecard", {"fixtureId": fixture.get("id")})
        return scorecard_record(fixture, card, target_date, venue_id, venue_name)
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = {pool.submit(fetch_one, fixture): fixture for fixture in fixtures[:80]}
        for future in as_completed(jobs):
            try:
                record = future.result()
                if record:
                    found.append(record)
            except Exception as exc:
                print("Scorecard " + str(jobs[future].get("id")) + " unavailable: " + str(exc)[:160], file=sys.stderr)
    found.sort(key=lambda x: x.get("date") or "", reverse=True)
    # Deduplicate by date + exact team pair + innings totals.
    unique = {}
    for item in found:
        key = (item["date"], tuple(sorted(norm_team(x) for x in item["teams"].split(" vs "))),
               tuple(sorted(int(re.match(r"\s*(\d+)", x).group(1)) for x in item["score"].split(" vs "))))
        unique.setdefault(key, item)
    sample = list(unique.values())[:10]
    data["cricket_australia_venue_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["cricket_australia_venue_source"] = feed_url
    data["cricket_australia_venue_records_found"] = len(unique)
    if len(sample) == 10:
        data["venue_last_10_matches"] = sample
        data["venue_last_10_source"] = "Cricket Australia official venue fixtures and scorecards"
        stats = venue_metrics(sample)
        data["ground_stats"] = {"venue_last_10": stats}
        data["same_ground_last_5"] = build_same_ground(list(unique.values()), teams)
        print("Cricket Australia official venue sample: 10/10; same-ground by-team coverage: " +
              ", ".join(team + "=" + str(len((data["same_ground_last_5"].get("by_team") or {}).get(team, []))) for team in teams))
    else:
        data["venue_last_10_matches"] = sample
        data["venue_last_10_source"] = "Cricket Australia official venue fixtures and scorecards (partial)"
        data["same_ground_last_5"] = build_same_ground(list(unique.values()), teams)
        print("Cricket Australia venue sample incomplete: " + str(len(sample)) + "/10; report remains blocked.")
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("Cricket Australia venue collector failed safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
