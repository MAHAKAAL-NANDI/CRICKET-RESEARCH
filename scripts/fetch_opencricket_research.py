#!/usr/bin/env python3
"""Refresh shared H2H, team-form and venue panels from OpenCricket Starter.

Uses only documented Starter endpoints: search, match lists and match summaries.
It does not collect player histories, live scores or paid ball-by-ball data.
"""
import json
import os
import re
import sys
import time
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from scripts.fetch_opencricket_profiles import api_get, search_rows, norm
except ImportError:
    from fetch_opencricket_profiles import api_get, search_rows, norm

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
SOURCE_NAME = "OpenCricket API (Cricsheet/ESPN match summaries)"
MAX_DETAILS = max(1, min(int(os.getenv("OPENCRICKET_MAX_DETAILS", "20")), 30))
RATE_SECONDS = 6.1


def rows_from(payload):
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        for key in ("matches", "results", "items"):
            rows = data.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
    return []


def exact_entity_id(rows, name, kind, city=""):
    wanted = norm(name)
    exact = [
        row for row in rows
        if isinstance(row, dict)
        and row.get("id")
        and row.get("type") in (None, kind)
        and norm(row.get("name")) == wanted
    ]
    if len(exact) == 1:
        return str(exact[0]["id"])
    if kind == "venue" and city:
        candidates = [
            row for row in rows
            if isinstance(row, dict) and row.get("id")
            and row.get("type") in (None, kind)
            and norm(row.get("city")) == norm(city)
            and (norm(row.get("name")) == wanted
                 or norm(row.get("name")).startswith(wanted)
                 or wanted.startswith(norm(row.get("name"))))
        ]
        if len(candidates) == 1:
            return str(candidates[0]["id"])
    return None


def match_id(row):
    return str(row.get("id") or row.get("match_id") or "").strip()


def match_date(row):
    value = str(row.get("date") or row.get("start_date") or row.get("starting_at") or "")[:10]
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return ""


def match_teams(row):
    teams = row.get("teams")
    if isinstance(teams, list):
        return [team for team in teams if isinstance(team, dict)]
    if isinstance(teams, dict):
        return [team for team in teams.values() if isinstance(team, dict)]
    return []


def team_matches(row, team_id, team_name):
    wanted = norm(team_name)
    for team in match_teams(row):
        if str(team.get("id") or "") == str(team_id) or norm(team.get("name")) == wanted:
            return True
    return False


def opponent_matches(row, opponent_id, opponent_name):
    wanted = norm(opponent_name)
    for team in match_teams(row):
        if str(team.get("id") or "") == str(opponent_id) or norm(team.get("name")) == wanted:
            return True
    return False


def result_text(summary):
    result = summary.get("result")
    if isinstance(result, dict):
        return str(result.get("text") or result.get("description") or result.get("result") or "").strip()
    return str(result or "").strip()


def is_completed(row):
    status = str(row.get("status") or row.get("state") or "").casefold()
    if any(word in status for word in ("upcoming", "scheduled", "live", "in progress")):
        return False
    return bool(result_text(row) or row.get("winner_id") or row.get("innings"))


def format_score(total):
    if not isinstance(total, dict) or total.get("runs") is None:
        return ""
    runs = int(total["runs"])
    wickets = total.get("wickets")
    score = f"{runs}/{int(wickets)}" if wickets is not None else str(runs)
    overs = total.get("overs")
    if overs not in (None, ""):
        score += f" ({str(overs).strip()})"
    return score


def innings_rows(summary):
    rows = [row for row in (summary.get("innings") or [])
            if isinstance(row, dict) and not row.get("super_over")]
    def order(row):
        try:
            return int(row.get("number") or 0)
        except (TypeError, ValueError):
            return 0
    return sorted(rows, key=order)


def summary_has_totals(row):
    inns = innings_rows(row)
    teams = match_teams(row)
    return len(inns) >= 2 and len(teams) >= 2 and bool(result_text(row))


def source_for(summary, meta, endpoint):
    source = summary.get("source") or {}
    url = source.get("url") if isinstance(source, dict) else ""
    if not str(url or "").startswith("https://"):
        url = str(meta.get("source_url") or "")
    if not str(url or "").startswith("https://"):
        url = endpoint
    return str(url)


def merge_rows(existing, incoming, key_fn, limit):
    merged = {}
    for row in list(existing or []) + list(incoming or []):
        if not isinstance(row, dict):
            continue
        key = key_fn(row)
        if key and key not in {"", None}:
            merged[key] = row
    return sorted(merged.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:limit]


def normalized_scoreline(value):
    parts = re.split(r"\s+vs\s+", str(value or ""), maxsplit=1, flags=re.I)
    return tuple(re.sub(r"\s*\([^)]*\)", "", part).strip() for part in parts)


def team_form_result(summary, team_id, team_name):
    winner_id = str(summary.get("winner_id") or "")
    if winner_id:
        return "Won" if winner_id == str(team_id) else "Lost"
    result = result_text(summary).casefold()
    if "tie" in result:
        return "Tied"
    if "no result" in result or "abandoned" in result:
        return "No Result"
    if "draw" in result:
        return "Draw"
    if result.startswith(str(team_name).casefold()) and "won" in result:
        return "Won"
    if "won" in result:
        return "Lost"
    return "No Result"


def summary_team_scores(summary):
    teams_by_id = {str(t.get("id") or ""): str(t.get("name") or "") for t in match_teams(summary)}
    scores = []
    for inn in innings_rows(summary):
        team_id = str(inn.get("team_id") or "")
        team_name = str(inn.get("team") or teams_by_id.get(team_id) or "")
        score = format_score(inn.get("total") or {})
        if team_name and score:
            scores.append({"id": team_id, "name": team_name, "score": score})
    return scores


def panel_rows(summary, meta, endpoint, target):
    scores = summary_team_scores(summary)
    if len(scores) < 2:
        return None
    day = match_date(summary)
    if not day or day >= str(target.get("date") or ""):
        return None
    teams = [row["name"] for row in scores[:2]]
    scoreline = " vs ".join(row["score"] for row in scores[:2])
    teamline = " vs ".join(teams)
    source_url = source_for(summary, meta, endpoint)
    source_list = list(dict.fromkeys([endpoint, source_url]))
    venue = summary.get("venue") or {}
    if isinstance(venue, dict):
        venue = venue.get("name") or venue.get("city") or ""
    return {
        "date": day, "teams": teamline, "score": scoreline,
        "result": result_text(summary) or "No Result",
        "venue": str(venue or target.get("venue") or ""),
        "source": source_url, "sources": source_list,
        "source_name": SOURCE_NAME, "match_id": match_id(summary),
        "format": str(summary.get("format") or ""),
        "_scores": scores,
    }


def recent_rows(rows, target_date):
    unique = {}
    for row in rows:
        day = match_date(row)
        mid = match_id(row)
        if day and day < target_date and mid and is_completed(row):
            unique[mid] = row
    return sorted(unique.values(), key=lambda row: match_date(row), reverse=True)


def shared_panels_complete(data, team1, team2):
    def complete(rows, count, fields):
        rows = list(rows or [])[:count]
        return len(rows) == count and all(all(row.get(field) for field in fields) for row in rows)
    same = data.get("same_ground_last_5") or {}
    return (
        complete(data.get("h2h_last_5"), 5, ("date", "teams", "score", "result", "source"))
        and complete((data.get("team_last_5") or {}).get(team1), 5, ("date", "opponent", "score", "opponent_score", "result", "source"))
        and complete((data.get("team_last_5") or {}).get(team2), 5, ("date", "opponent", "score", "opponent_score", "result", "source"))
        and complete(data.get("venue_last_10_matches"), 10, ("date", "teams", "score", "result", "source"))
        and bool(same.get("verified"))
        and complete(same.get("matches"), 5, ("date", "teams", "score", "result", "source"))
    )


def recent_success(data, team1, team2, target_date, now=None):
    record = data.get("opencricket_shared_research") or {}
    if record.get("target_match_key") != "|".join((team1, team2, target_date)) or record.get("status") != "success":
        return False
    if not shared_panels_complete(data, team1, team2):
        return False
    try:
        checked = datetime.fromisoformat(str(record.get("checked_at") or "").replace("Z", "+00:00"))
        current = now or datetime.now(timezone.utc)
        if checked.tzinfo is None or current.tzinfo is None:
            return False
        age = (current.astimezone(timezone.utc) - checked.astimezone(timezone.utc)).total_seconds()
        max_age = max(1, min(int(os.getenv("OPENCRICKET_SHARED_REFRESH_HOURS", "6")), 24)) * 3600
        return 0 <= age < max_age
    except (TypeError, ValueError, OverflowError):
        return False


def main_collect(data, key, get=api_get, sleep=time.sleep):
    target = data.get("target_match") or {}
    team1 = str(target.get("team_1") or "").strip()
    team2 = str(target.get("team_2") or "").strip()
    target_date = str(target.get("date") or "").strip()
    venue_full = str(target.get("venue") or "").strip()
    if not all((team1, team2, target_date, venue_full)):
        return 0, ["Target fixture is missing team/date/venue fields."]
    try:
        target_day = date.fromisoformat(target_date)
    except ValueError:
        return 0, ["Target fixture date is invalid."]

    if recent_success(data, team1, team2, target_date):
        return 0, ["Skipped: complete OpenCricket shared panels were already refreshed for this fixture within the freshness window."]

    gender_text = " ".join((team1, team2, str(target.get("competition") or "")))
    gender = "female" if re.search(r"\b(?:women|womens|w)\b", gender_text, re.I) else "male"
    from_date = (target_day - timedelta(days=365)).isoformat()
    to_date = (target_day - timedelta(days=1)).isoformat()
    venue_name = venue_full.split(",", 1)[0].strip()
    city = venue_full.split(",", 2)[1].strip() if "," in venue_full else ""

    requests = 0
    last_call = [0.0]
    errors = []
    detail_cache = {}
    detail_requests = [0]

    def call(path, params=None):
        nonlocal requests
        elapsed = time.monotonic() - last_call[0] if last_call[0] else RATE_SECONDS
        if last_call[0] and elapsed < RATE_SECONDS:
            sleep(RATE_SECONDS - elapsed)
        payload, headers, url = get(path, key, params)
        last_call[0] = time.monotonic()
        requests += 1
        return payload, headers, url

    try:
        team1_payload, _, _ = call("/search", {"q": team1, "type": "team", "limit": 10})
        team1_id = exact_entity_id(search_rows(team1_payload), team1, "team")
        team2_payload, _, _ = call("/search", {"q": team2, "type": "team", "limit": 10})
        team2_id = exact_entity_id(search_rows(team2_payload), team2, "team")
        venue_payload, _, _ = call("/search", {"q": venue_name, "type": "venue", "limit": 10})
        venue_id = exact_entity_id(search_rows(venue_payload), venue_name, "venue", city)
        if not team1_id or not team2_id or not venue_id:
            errors.append("Could not resolve a unique exact team and venue ID from OpenCricket search.")
            return 0, errors

        params_common = {"from": from_date, "to": to_date, "limit": 100}
        team1_list, _, _ = call("/matches", {**params_common, "team": team1_id, "gender": gender})
        team2_list, _, _ = call("/matches", {**params_common, "team": team2_id, "gender": gender})
        venue_list, _, _ = call("/matches", {**params_common, "venue": venue_id})
    except urllib.error.HTTPError as exc:
        return 0, [f"OpenCricket shared research HTTP {exc.code}."]
    except Exception as exc:
        return 0, ["OpenCricket shared research request failed: " + str(exc)[:180]]

    team1_rows = [row for row in recent_rows(rows_from(team1_list), target_date) if team_matches(row, team1_id, team1)]
    team2_rows = [row for row in recent_rows(rows_from(team2_list), target_date) if team_matches(row, team2_id, team2)]
    venue_rows = recent_rows(rows_from(venue_list), target_date)
    venue_rows = [row for row in venue_rows if not isinstance(row.get("venue"), dict)
                  or not row["venue"].get("id") or str(row["venue"].get("id")) == venue_id]
    h2h_candidates = [row for row in team1_rows if opponent_matches(row, team2_id, team2)]
    selected = team1_rows[:5] + team2_rows[:5] + h2h_candidates[:5] + venue_rows[:10]
    selected_by_id = {}
    for row in selected:
        mid = match_id(row)
        if mid:
            selected_by_id[mid] = row

    def load_summary(row):
        mid = match_id(row)
        if mid in detail_cache:
            return detail_cache[mid]
        summary = row
        meta = {}
        endpoint = "https://opencricketapi.com/v1/matches/" + mid
        if not summary_has_totals(summary):
            if detail_requests[0] >= MAX_DETAILS:
                errors.append("OpenCricket detail-request cap reached; some panel rows remain incomplete.")
                return None
            try:
                payload, _, endpoint = call("/matches/" + mid)
                detail_requests[0] += 1
                summary = payload.get("data") if isinstance(payload, dict) else None
                meta = (payload.get("meta") or {}) if isinstance(payload, dict) else {}
            except Exception as exc:
                errors.append(mid + ": summary unavailable: " + str(exc)[:120])
                return None
        else:
            meta = row.get("meta") or {}
        if not isinstance(summary, dict) or not summary_has_totals(summary):
            errors.append(mid + ": match summary did not include two innings totals.")
            return None
        result = (summary, meta, endpoint)
        detail_cache[mid] = result
        return result

    loaded = {}
    for mid, row in selected_by_id.items():
        result = load_summary(row)
        if result:
            loaded[mid] = result

    def rows_for(source_rows):
        output = []
        for row in source_rows:
            mid = match_id(row)
            if mid not in loaded:
                continue
            summary, meta, endpoint = loaded[mid]
            parsed = panel_rows(summary, meta, endpoint, target)
            if parsed:
                output.append(parsed)
        return output

    team1_panels = rows_for(team1_rows)
    team2_panels = rows_for(team2_rows)
    h2h_panels = rows_for(h2h_candidates)
    venue_panels = rows_for(venue_rows)

    def team_form(team_name, opponent_name, team_id, rows):
        output = []
        for row in rows:
            scores = row["_scores"]
            own = next((s for s in scores if s["id"] == team_id or norm(s["name"]) == norm(team_name)), None)
            opp = next((s for s in scores if s is not own), None)
            if not own or not opp:
                continue
            summary = loaded.get(row["match_id"], ({}, {}, ""))[0]
            output.append({
                "date": row["date"], "opponent": opp["name"],
                "score": own["score"], "opponent_score": opp["score"],
                "result": team_form_result(summary, team_id, team_name),
                "source": row["source"], "sources": row["sources"],
                "match_id": row["match_id"], "format": row["format"],
            })
        return output[:5]

    form1 = team_form(team1, team2, team1_id, team1_panels)
    form2 = team_form(team2, team1, team2_id, team2_panels)

    h2h_out = []
    for row in h2h_panels:
        scores = row["_scores"]
        one = next((s for s in scores if s["id"] == team1_id or norm(s["name"]) == norm(team1)), None)
        two = next((s for s in scores if s["id"] == team2_id or norm(s["name"]) == norm(team2)), None)
        if one and two:
            h2h_out.append({
                "date": row["date"], "teams": f"{team1} vs {team2}",
                "score": f"{one['score']} vs {two['score']}",
                "result": row["result"], "source": row["source"],
                "sources": row["sources"], "match_id": row["match_id"],
            })

    venue_out = []
    for row in venue_panels:
        clean = {k: v for k, v in row.items() if not k.startswith("_")}
        venue_out.append(clean)

    def form_key(row):
        return (str(row.get("date") or ""), norm(row.get("opponent")), str(row.get("format") or ""))
    def h2h_key(row):
        return (str(row.get("date") or ""), norm(row.get("teams")), normalized_scoreline(row.get("score")))
    def venue_key(row):
        return (str(row.get("date") or ""), norm(row.get("teams")), norm(row.get("score")))

    data.setdefault("team_last_5", {})
    data["team_last_5"][team1] = merge_rows(data["team_last_5"].get(team1), form1, form_key, 5)
    data["team_last_5"][team2] = merge_rows(data["team_last_5"].get(team2), form2, form_key, 5)
    data["h2h_last_5"] = merge_rows(data.get("h2h_last_5"), h2h_out, h2h_key, 5)
    data["venue_last_10_matches"] = merge_rows(data.get("venue_last_10_matches"), venue_out, venue_key, 10)

    if len(data["venue_last_10_matches"]) >= 5:
        same_matches = data["venue_last_10_matches"][:5]
        by_team = {}
        for team_name in (team1, team2):
            team_rows = []
            for item in same_matches:
                sides = str(item.get("teams") or "").split(" vs ")
                scores = str(item.get("score") or "").split(" vs ")
                if len(sides) != 2 or len(scores) != 2:
                    continue
                idx = next((i for i, side in enumerate(sides) if norm(side) == norm(team_name)), None)
                if idx is None:
                    continue
                team_rows.append({
                    "date": item.get("date"), "opponent": sides[1-idx],
                    "score": scores[idx], "opponent_score": scores[1-idx],
                    "result": ("No Result" if "no result" in str(item.get("result") or "").casefold() else
                               "Tied" if "tie" in str(item.get("result") or "").casefold() else
                               "Won" if team_name.casefold() in str(item.get("result") or "").casefold() and "won" in str(item.get("result") or "").casefold() else "Lost"),
                    "source": item.get("source"),
                })
            by_team[team_name] = team_rows[:5]
        data["same_ground_last_5"] = {
            "verified": True, "source": SOURCE_NAME, "matches": same_matches,
            "by_team": by_team,
        }

    checked = datetime.now(timezone.utc).isoformat()
    key = "|".join((team1, team2, target_date))
    panels_complete = shared_panels_complete(data, team1, team2)
    data["opencricket_shared_research"] = {
        "target_match_key": key, "status": "success" if panels_complete else "partial",
        "checked_at": checked, "requests": requests, "errors": errors[:10],
        "source": "OpenCricket Starter API; Cricsheet ODC-By 1.0 / ESPN-labeled additions",
    }
    if form1 or form2 or h2h_out or venue_out:
        data.setdefault("sections_refresh_source", {})["shared_match_panels"] = {
            "provider": SOURCE_NAME, "checked_at": checked, "request_count": requests,
            "source_url": "https://opencricketapi.com/docs",
        }
    return requests, errors


def main():
    key = os.getenv("OPENCRICKET_API_KEY", "").strip()
    if not key:
        print("OPENCRICKET_API_KEY is not configured; shared research fallback skipped.")
        return 0
    data = json.loads(DATA.read_text(encoding="utf-8"))
    requests, errors = main_collect(data, key)
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OpenCricket shared research requests: {requests}; H2H={len(data.get('h2h_last_5') or [])}; venue={len(data.get('venue_last_10_matches') or [])}.")
    for error in errors[:5]:
        print("Warning: " + error, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
