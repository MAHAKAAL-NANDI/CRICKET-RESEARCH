#!/usr/bin/env python3
"""Section-oriented completeness audit against the canonical Sources Hub.

This is an audit, not a substitute for the final report/XI validators. It fails
closed on missing evidence and writes a run-local status artifact only.
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HUB_PATH = ROOT / "output" / "source_hub.json"
FIXTURE_PATH = ROOT / "data" / "fixture.json"
STATUS_PATH = ROOT / "output" / "section_research_status.json"

SECTION_CONTRACTS = (
    ("h2h_last_5", "Last 5 head-to-head", "match", 5, ("h2h_last_5",),
     ("date", "teams", "score", "result")),
    ("team_form_last_5", "Last 5 overall form per team", "team_form", 5, ("team_last_5",),
     ("date", "team", "opponent", "score", "opponent_score", "result")),
    ("venue_last_10", "Last 10 completed matches at target venue", "match", 10, ("venue_last_10_matches",),
     ("date", "teams", "score", "result", "venue")),
    ("player_histories", "Player batting and bowling histories", "player_appearance", 1, ("player_histories",),
     ("date", "opponent", "match_id", "format", "batting", "bowling")),
    ("squads", "Full published squads with source", "squad", 2, ("squads",),
     ("team", "players")),
    ("official_playing_xi", "Exact-fixture verified official playing XI", "playing_xi", 2, ("official_playing_xi",),
     ("team", "players", "source", "target_match_key")),
)

def _norm(value):
    return " ".join(str(value or "").casefold().split())

def _source_urls(record):
    urls = []
    data = record.get("data") or {}
    for item in record.get("sources") or []:
        if isinstance(item, dict) and str(item.get("url") or "").startswith("https://"):
            urls.append(str(item["url"]))
    for key in ("source_url", "source"):
        value = data.get(key)
        if isinstance(value, str) and value.startswith("https://"):
            urls.append(value)
    return sorted(set(urls))

def _scorecard_complete(data):
    sides = re.split(r"\s+vs\.?\s+", str(data.get("teams") or ""), flags=re.I)
    scores = re.split(r"\s+vs\.?\s+", str(data.get("score") or ""), flags=re.I)
    if len(sides) != 2 or len(scores) != 2 or not all(_norm(x) for x in sides):
        return False
    if not all(re.match(r"^\s*\d+", str(x)) for x in scores):
        return False
    result = _norm(data.get("result"))
    return bool(result) and result not in {
        "scheduled", "upcoming", "fixture", "not started", "yet to begin",
        "live", "in progress", "—", "-"
    }

def section_status(hub, key, title, record_type, minimum, section_tags, fields,
                  target_date, target_venue, teams, target_match_key):
    candidates = []
    for record in hub.get("records") or []:
        if record.get("record_type") != record_type:
            continue
        data = record.get("data") or {}
        urls = _source_urls(record)
        if not urls:
            continue
        day = str(data.get("date") or "")
        if day and day >= target_date:
            continue
        if record_type in {"match", "team_form", "player_appearance"} and not day:
            continue
        if key == "h2h_last_5":
            sides = [_norm(x) for x in re.split(r"\s+vs\.?\s+", str(data.get("teams") or ""), flags=re.I)]
            if len(sides) != 2 or set(sides) != {_norm(teams[0]), _norm(teams[1])}:
                continue
            if not _scorecard_complete(data):
                continue
        elif key == "team_form_last_5":
            if _norm(data.get("team")) not in {_norm(teams[0]), _norm(teams[1])}:
                continue
            if not data.get("opponent") or not re.match(r"^\s*\d+", str(data.get("score") or "")):
                continue
            if not re.match(r"^\s*\d+", str(data.get("opponent_score") or "")) or not _norm(data.get("result")):
                continue
        elif key == "venue_last_10":
            if _norm(target_venue) not in _norm(data.get("venue")) or not _scorecard_complete(data):
                continue
        elif key == "official_playing_xi":
            if data.get("target_match_key") != target_match_key:
                continue
        if not all(data.get(field) not in (None, "", [], {}) for field in fields):
            continue
        candidates.append((day, record.get("record_id"), data, urls))
    candidates.sort(key=lambda item: item[0], reverse=True)
    unique = {}
    for day, rid, data, urls in candidates:
        unique.setdefault(rid, (day, data, urls))
    found = len(unique)
    urls = sorted({url for _, _, srcs in unique.values() for url in srcs})
    return {"section": key, "title": title, "records_found": found,
            "minimum_records": minimum, "complete": found >= minimum,
            "source_urls": urls}

def _published_squads(hub, teams):
    found = {}
    for row in hub.get("records") or []:
        if row.get("record_type") != "squad":
            continue
        data = row.get("data") or {}
        team = _norm(data.get("team"))
        players = data.get("players")
        if team in {_norm(x) for x in teams} and isinstance(players, list):
            found[team] = [str(name).strip() for name in players if str(name or "").strip()]
    return found

def _player_history_coverage(hub, teams):
    squads = _published_squads(hub, teams)
    appearance_rows = [row for row in hub.get("records") or []
                       if row.get("record_type") == "player_appearance" and _source_urls(row)]
    coverage = {}
    for team in teams:
        names = squads.get(_norm(team), [])
        team_coverage = {}
        for name in names:
            matches = set()
            for row in appearance_rows:
                data = row.get("data") or {}
                player = _norm(row.get("player") or data.get("player") or data.get("player_name"))
                if player != _norm(name):
                    continue
                if not all(data.get(k) not in (None, "", [], {}) for k in
                           ("date", "opponent", "match_id", "format", "batting", "bowling")):
                    continue
                matches.add(str(data.get("match_id") or (str(data.get("date")) + "|" + str(data.get("opponent")))))
            team_coverage[name] = len(matches)
        coverage[team] = team_coverage
    return squads, coverage

def build_status(hub, fixture):
    target = fixture.get("target_match") or hub.get("target_match") or {}
    teams = (str(target.get("team_1") or ""), str(target.get("team_2") or ""))
    target_date = str(target.get("date") or "")
    target_venue = str(target.get("venue") or "")
    match_key = "|".join((teams[0], teams[1], target_date))
    sections = [section_status(hub, *contract, target_date, target_venue, teams, match_key)
                for contract in SECTION_CONTRACTS]

    form_rows = [row for row in hub.get("records") or []
                 if row.get("record_type") == "team_form"
                 and str((row.get("data") or {}).get("date") or "") < target_date
                 and _source_urls(row)]
    form_counts = {team: len({row.get("record_id") for row in form_rows
                              if _norm((row.get("data") or {}).get("team")) == _norm(team)
                              and (row.get("data") or {}).get("opponent")
                              and re.match(r"^\s*\d+", str((row.get("data") or {}).get("score") or ""))
                              and re.match(r"^\s*\d+", str((row.get("data") or {}).get("opponent_score") or ""))
                              and _norm((row.get("data") or {}).get("result")) not in {"scheduled", "upcoming", "fixture", "not started", "yet to begin", "live", "in progress", "—", "-"})
                   for team in teams}
    form_section = next(item for item in sections if item["section"] == "team_form_last_5")
    form_section["records_by_team"] = form_counts
    form_section["complete"] = all(count >= 5 for count in form_counts.values())
    form_section["records_found"] = sum(form_counts.values())

    squads, player_coverage = _player_history_coverage(hub, teams)
    player_section = next(item for item in sections if item["section"] == "player_histories")
    player_section["players_by_team"] = {
        team: {"published_squad_count": len(squads.get(_norm(team), [])),
               "players_with_10_histories": sum(count >= 10 for count in player_coverage.get(team, {}).values()),
               "coverage": player_coverage.get(team, {})}
        for team in teams
    }
    player_section["complete"] = (
        all(len(squads.get(_norm(team), [])) > 0 for team in teams)
        and all(count >= 10 for team in teams for count in player_coverage.get(team, {}).values())
        and all(len(player_coverage.get(team, {})) == len(squads.get(_norm(team), [])) for team in teams)
    )
    player_section["records_found"] = sum(sum(v.values()) for v in player_coverage.values())

    squad_section = next(item for item in sections if item["section"] == "squads")
    squad_section["teams_found"] = {team: len(squads.get(_norm(team), [])) for team in teams}
    squad_section["complete"] = all(\n        len(squads.get(_norm(team), [])) > 0\n        and len({_norm(name) for name in squads.get(_norm(team), [])}) == len(squads.get(_norm(team), []))\n        for team in teams\n    )

    same_ground = []
    same_ground_counts = {}
    for team in teams:
        matches = set()
        for row in hub.get("records") or []:
            if row.get("record_type") != "match" or not _source_urls(row):
                continue
            data = row.get("data") or {}
            if str(data.get("date") or "") >= target_date:
                continue
            if _norm(target_venue) not in _norm(data.get("venue")) or not _scorecard_complete(data):
                continue
            sides = [_norm(x) for x in re.split(r"\s+vs\.?\s+", str(data.get("teams") or ""), flags=re.I)]
            if len(sides) == 2 and _norm(team) in sides:
                fingerprint = "|".join((str(data.get("match_id") or ""),
                                        _norm(data.get("date")), "|".join(sorted(sides)),
                                        _norm(data.get("venue")), _norm(data.get("score"))))
                matches.add(fingerprint)
        same_ground_counts[team] = len(matches)
    sections.append({"section": "same_ground_each_team_last_5",
                     "title": "Each team's own last 5 at target venue",
                     "records_by_team": same_ground_counts,
                     "minimum_records_per_team": 5,
                     "complete": all(count >= 5 for count in same_ground_counts.values())})
    return {"target_match": target, "complete": all(item.get("complete") for item in sections),
            "sections": sections,
            "policy": "Audit only. Final report, venue metrics and exact-fixture XI validators remain mandatory."}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hub", type=Path, default=HUB_PATH)
    parser.add_argument("--fixture", type=Path, default=FIXTURE_PATH)
    parser.add_argument("--output", type=Path, default=STATUS_PATH)
    args = parser.parse_args()
    hub = json.loads(args.hub.read_text(encoding="utf-8"))
    fixture = json.loads(args.fixture.read_text(encoding="utf-8"))
    status = build_status(hub, fixture)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(status, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    incomplete = [item["section"] for item in status["sections"] if not item.get("complete")]
    print("Section research audit: " + ("all sections meet audit contracts" if not incomplete
          else "incomplete: " + ", ".join(incomplete)))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
