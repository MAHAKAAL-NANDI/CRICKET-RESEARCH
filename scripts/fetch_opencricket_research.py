#!/usr/bin/env python3
"""Collect section-level match history from OpenCricket API as a fallback source.

This adapter supplements, never fabricates, H2H, team form and exact-ground
samples. OpenCricket Starter coverage is limited to the last 12 months and
1,000 requests/month; all provider/source metadata is retained per record.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://opencricketapi.com/v1"
API_KEY_ENV = "OPENCRICKET_API_KEY"
USER_AGENT = "MAHAKAAL-NANDI-CRICKET-RESEARCH/1.0"


def norm(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).split())


def api_get(path, params=None, api_key=None):
    query = urllib.parse.urlencode(params or {})
    url = BASE + path + (("?" + query) if query else "")
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + (api_key or ""),
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict) or "error" in payload:
        error = (payload.get("error") or {}) if isinstance(payload, dict) else {}
        raise RuntimeError("OpenCricket API error: " + str(error.get("code") or "invalid_response"))
    if "data" not in payload or not isinstance(payload.get("meta"), dict):
        raise RuntimeError("OpenCricket API response missing data/meta envelope")
    return payload["data"], payload["meta"], url


def find_entity(name, entity_type, api_key):
    rows, meta, request_url = api_get("/search", {"q": name, "type": entity_type, "limit": 20}, api_key)
    if not isinstance(rows, list):
        return None
    exact = [row for row in rows if isinstance(row, dict) and norm(row.get("name")) == norm(name)
             and row.get("type") == entity_type and row.get("id")]
    if len(exact) == 1:
        return {"id": str(exact[0]["id"]), "name": str(exact[0]["name"]),
                "source_url": request_url, "source_name": str(meta.get("source") or "OpenCricket")}
    return None


def list_matches(filters, api_key, max_pages=4):
    rows, all_meta = [], None
    cursor = None
    for _ in range(max_pages):
        params = dict(filters)
        params["limit"] = 100
        if cursor:
            params["cursor"] = cursor
        page, meta, _ = api_get("/matches", params, api_key)
        if not isinstance(page, list):
            break
        rows.extend(row for row in page if isinstance(row, dict))
        all_meta = meta
        cursor = meta.get("next_cursor")
        if not cursor:
            break
    return rows, all_meta or {}


def format_ok(value, target):
    value = norm(value)
    target = norm(target)
    if target in {"t20", "t20i", "it20"}:
        return value == "t20"
    if target in {"odi", "wodi"}:
        return value == "odi"
    if target in {"test", "wtest"}:
        return value == "test"
    return value == target


def match_sides(row):
    teams = row.get("teams") or []
    if not isinstance(teams, list) or len(teams) != 2:
        return []
    return [team for team in teams if isinstance(team, dict) and team.get("id") and team.get("name")]


def score_for_team(row, team_id):
    innings = row.get("innings") or []
    found = [item for item in innings if isinstance(item, dict)
             and str(item.get("team_id") or "") == str(team_id)
             and not item.get("super_over")]
    if not found:
        return None
    item = found[0]
    if item.get("runs") is None or item.get("wickets") is None or item.get("overs") in (None, ""):
        return None
    return f'{int(item["runs"])}/{int(item["wickets"])} ({item["overs"]})'


def normalize_match(row, meta, target_format, target_gender):
    if str(row.get("gender") or "").casefold() != target_gender:
        return None
    if not format_ok(row.get("format"), target_format):
        return None
    date = str(row.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return None
    sides = match_sides(row)
    if len(sides) != 2:
        return None
    score_a = score_for_team(row, sides[0]["id"])
    score_b = score_for_team(row, sides[1]["id"])
    if not score_a or not score_b:
        return None
    venue = row.get("venue") or {}
    venue_name = venue.get("name") if isinstance(venue, dict) else str(venue or "")
    match_id = str(row.get("id") or "")
    if not match_id:
        return None
    source_url = BASE + "/matches/" + urllib.parse.quote(match_id, safe="")
    winner_id = str(row.get("winner_id") or "")
    winner = next((side["name"] for side in sides if str(side["id"]) == winner_id), "")
    result = str(row.get("result") or "").strip()
    if not result and winner:
        result = winner + " won"
    source_name = str(row.get("source") or meta.get("source") or "OpenCricket")
    return {
        "date": date,
        "teams": sides[0]["name"] + " vs " + sides[1]["name"],
        "score": score_a + " vs " + score_b,
        "result": result or "No result",
        "venue": str(venue_name or ""),
        "source": source_url,
        "source_url": source_url,
        "source_name": source_name,
        "source_match_id": match_id,
        "source_provider": "OpenCricket API",
        "underlying_source": source_name,
        "underlying_source_url": str(meta.get("source_url") or ""),
        "format": str(row.get("format") or ""),
        "gender": str(row.get("gender") or ""),
        "competition": str((row.get("competition") or {}).get("name") or ""),
        "winner": winner,
        "team_rows": [
            {"name": sides[0]["name"], "score": score_a},
            {"name": sides[1]["name"], "score": score_b},
        ],
    }


def unique_merge(existing, additions, limit, key_fn):
    merged = {}
    for row in list(existing or []) + list(additions or []):
        if not isinstance(row, dict):
            continue
        key = key_fn(row)
        if key is None:
            continue
        if key not in merged:
            merged[key] = dict(row)
        else:
            prior = merged[key]
            for field, value in row.items():
                if prior.get(field) in (None, "") and value not in (None, ""):
                    prior[field] = value
            sources = list(prior.get("sources") or [])
            for source in (prior.get("source"), row.get("source")):
                if source and source not in sources:
                    sources.append(source)
            if sources:
                prior["sources"] = sources
    return sorted(merged.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:limit]


def section_key(row):
    date = str(row.get("date") or "")
    teams = tuple(sorted(norm(x) for x in str(row.get("teams") or "").split(" vs ") if norm(x)))
    score_parts = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
    score_values = []
    for part in score_parts:
        match = re.match(r"\s*(\d+)", part)
        if match:
            score_values.append(match.group(1))
    score = tuple(sorted(score_values))
    if not date or len(teams) != 2 or len(score) != 2:
        return None
    return date, teams, score


def to_team_form(row, team_name):
    sides = row.get("team_rows") or []
    own = next((side for side in sides if norm(side.get("name")) == norm(team_name)), None)
    opp = next((side for side in sides if norm(side.get("name")) != norm(team_name)), None)
    if not own or not opp:
        return None
    result = row.get("result") or ""
    if row.get("winner") and norm(row["winner"]) == norm(team_name):
        result = "Won"
    elif row.get("winner"):
        result = "Lost"
    return {
        "date": row["date"], "opponent": opp["name"],
        "score": own["score"], "opponent_score": opp["score"],
        "result": result, "venue": row.get("venue", ""),
        "competition": row.get("competition", ""),
        "source": row["source"], "source_url": row["source_url"],
        "source_name": row.get("source_name", ""),
        "match_id": row.get("source_match_id", ""),
        "format": row.get("format", ""), "gender": row.get("gender", ""),
    }


def main():
    api_key = os.environ.get(API_KEY_ENV, "").strip()
    if not api_key:
        print("OPENCRICKET_API_KEY is not configured; optional section fallback skipped.")
        return 0

    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    teams = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    venue_name = str(target.get("venue") or "").split(",")[0].strip()
    target_date = str(target.get("date") or "")
    target_format = str(target.get("format") or "T20")
    team_label = " ".join(teams).casefold()
    target_gender = "female" if ("women" in team_label or re.search(r"\\b(w|womens|women)\\b", team_label)) else "male"
    if not all(teams) or not venue_name or not target_date:
        raise SystemExit("OpenCricket fallback: target fixture metadata is incomplete.")

    key = "|".join(teams + [target_date])
    prior = data.get("opencricket_research_status") or {}
    force = os.environ.get("FORCE_OPENCRICKET_REFRESH", "").casefold() == "true"
    try:
        checked = datetime.fromisoformat(str(prior.get("checked_at") or "").replace("Z", "+00:00"))
        if checked.tzinfo is None:
            checked = checked.replace(tzinfo=timezone.utc)
    except ValueError:
        checked = datetime.min.replace(tzinfo=timezone.utc)
    if prior.get("fixture_key") == key and not force and datetime.now(timezone.utc) - checked < timedelta(hours=6):
        print("OpenCricket section fallback is in its six-hour quota-protection cooldown.")
        return 0

    # OpenCricket Starter covers the last 12 months. Restrict requests accordingly.
    history_from = (datetime.strptime(target_date, "%Y-%m-%d").date() - timedelta(days=365)).isoformat()
    history_to = (datetime.strptime(target_date, "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
    common = {"format": "T20" if norm(target_format) in {"t20", "t20i", "it20"} else target_format,
              "gender": target_gender, "from": history_from, "to": history_to}
    diagnostics = {"fixture_key": key, "checked_at": datetime.now(timezone.utc).isoformat(),
                  "provider": "OpenCricket API", "sections": {}, "history_window": [history_from, history_to]}
    try:
        team_entities = [find_entity(name, "team", api_key) for name in teams]
        venue_entity = find_entity(venue_name, "venue", api_key)
        if not all(team_entities):
            raise RuntimeError("Could not resolve both exact team IDs from OpenCricket search.")
        team_rows = []
        normalized_by_team = {}
        for name, entity in zip(teams, team_entities):
            rows, meta = list_matches({**common, "team": entity["id"]}, api_key)
            normalized = [item for row in rows if (item := normalize_match(row, meta, target_format, target_gender))
                          and item["date"] < target_date]
            normalized_by_team[name] = normalized
            team_rows.extend(normalized)
        # Team form: merge source-specific records with existing records; keep five newest unique.
        forms = data.setdefault("team_last_5", {})
        for name in teams:
            additions = [form for row in normalized_by_team[name] if (form := to_team_form(row, name))]
            existing = forms.get(name) or []
            merged = unique_merge(existing, additions, 5,
                lambda r: (str(r.get("date") or ""), norm(r.get("opponent"))))
            forms[name] = merged
            diagnostics["sections"]["team_last_5:" + name] = len(additions)

        # H2H is drawn from team 1's match list and filtered to the exact opponent.
        h2h_additions = []
        for row in normalized_by_team[teams[0]]:
            side_names = [norm(x) for x in str(row.get("teams") or "").split(" vs ")]
            if norm(teams[1]) in side_names:
                h2h_additions.append(row)
        h2h = unique_merge(data.get("h2h_last_5") or [], h2h_additions, 5, section_key)
        data["h2h_last_5"] = h2h
        diagnostics["sections"]["h2h_last_5"] = len(h2h_additions)

        # Exact-ground matches use the venue ID, not a fuzzy venue text search.
        venue_additions = []
        if venue_entity:
            rows, meta = list_matches({**common, "venue": venue_entity["id"]}, api_key)
            for row in rows:
                item = normalize_match(row, meta, target_format, target_gender)
                if item and item["date"] < target_date and norm(item.get("venue")) == norm(venue_name):
                    venue_additions.append(item)
        existing_venue = data.get("venue_last_10_matches") or []
        venue_rows = unique_merge(existing_venue, venue_additions, 10, section_key)
        # Keep only exact target-ground records and never let another ground leak in.
        venue_rows = [row for row in venue_rows if norm(str(row.get("venue") or "").split(",")[0]) == norm(venue_name)][:10]
        data["venue_last_10_matches"] = venue_rows
        data["venue_last_10_source"] = "Multi-source exact-ground T20/T20I records; OpenCricket API used as an additional source"
        diagnostics["sections"]["venue_last_10_matches"] = len(venue_additions)
        same = data.get("same_ground_last_5") or {}
        same["matches"] = venue_rows[:5]
        same["verified"] = len(same["matches"]) == 5
        same["source"] = "Exact-ground records; each row retains its own source URL"
        by_team = {}
        for name in teams:
            by_team[name] = [to_team_form(row, name) for row in venue_rows
                             if norm(name) in [norm(x) for x in str(row.get("teams") or "").split(" vs ")]]
            by_team[name] = [row for row in by_team[name] if row][:5]
        same["by_team"] = by_team
        data["same_ground_last_5"] = same
        diagnostics["sections"]["same_ground_last_5"] = len(venue_rows)

        data["opencricket_research_status"] = diagnostics
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("OpenCricket section fallback complete: " + json.dumps(diagnostics["sections"], sort_keys=True))
        if len(venue_rows) < 10:
            print("OpenCricket returned only " + str(len(venue_rows)) + "/10 exact-ground matches; readiness remains blocked.")
        return 0
    except Exception as exc:
        diagnostics["error"] = str(exc)[:500]
        data["opencricket_research_status"] = diagnostics
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("OpenCricket fallback unavailable; existing verified records retained: " + str(exc), file=sys.stderr)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
