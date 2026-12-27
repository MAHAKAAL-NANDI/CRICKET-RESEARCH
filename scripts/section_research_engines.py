#!/usr/bin/env python3
"""Section-oriented completeness audit against the canonical Sources Hub.

Team labels are canonicalized across franchise and archive naming conventions.

This is an audit, not a substitute for the final report/XI validators. It fails
closed on missing evidence and writes a run-local status artifact only.
"""
import argparse
import json
import re
from pathlib import Path

try:
    from team_names import normalize_team_name as _team_norm
except ModuleNotFoundError:
    from scripts.team_names import normalize_team_name as _team_norm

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
)

def _norm(value):
    return " ".join(str(value or "").casefold().split())

def _venue_key(value):
    """Canonicalize venue labels while ignoring appended city/country metadata."""
    raw = _norm(value)
    if not raw:
        return ""
    first_segment = raw.split(",", 1)[0].strip()
    compact = re.sub(r"[^a-z0-9]+", " ", first_segment).strip()
    aliases = {
        "eden park outer oval": "kennards hire community oval",
        "engie stadium": "sydney showground stadium",
        "sydney showground stadium": "sydney showground stadium",
    }
    return aliases.get(compact, compact)

def _same_venue(left, right):
    left_key, right_key = _venue_key(left), _venue_key(right)
    return bool(left_key and right_key and left_key == right_key)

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
            sides = [_team_norm(x) for x in re.split(r"\s+vs\.?\s+", str(data.get("teams") or ""), flags=re.I)]
            if len(sides) != 2 or set(sides) != {_team_norm(teams[0]), _team_norm(teams[1])}:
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
            # Fixture labels may append city/country while provider labels do not.
            if not _same_venue(target_venue, data.get("venue")) or not _scorecard_complete(data):
                continue
            if str(data.get("format") or "").upper() not in {"T20", "T20I", "IT20"}:
                continue
            if str(data.get("gender") or "").casefold() not in {"male", "men", "m"}:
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

def _short_career_complete(profile, appearance_count):
    if not isinstance(profile, dict) or not (0 <= appearance_count < 10):
        return False
    # Source adapters may downgrade the summary label to
    # "partial_verified_history" while preserving a fully verified career
    # coverage object. The structured evidence and exact totals are the gate.
    coverage = profile.get("history_career_coverage") or {}
    try:
        career_total = int(coverage.get("career_t20_appearances"))
        record_total = int(coverage.get("verified_match_records"))
    except (TypeError, ValueError):
        return False
    if coverage.get("coverage_complete") is not True or career_total != appearance_count or record_total != appearance_count:
        return False
    if not profile.get("history_checked_at") or not profile.get("history_sources_checked"):
        return False
    evidence = coverage.get("evidence")
    if not isinstance(evidence, list) or len(evidence) < 2:
        return False
    urls, hosts = set(), set()
    official_hosts = {"cricket.com.au", "icc-cricket.com", "sydneythunder.com.au", "archive.nzc.nz"}
    independent_hosts = {"espncricinfo.com", "cricsheet.org", "cricbuzz.com", "cricketarchive.com"}
    for item in evidence:
        if not isinstance(item, dict):
            return False
        url = str(item.get("source_url") or "").strip()
        match = re.match(r"^https://([^/]+)", url, flags=re.I)
        if not match or not item.get("source_name") or not item.get("finding"):
            return False
        host = match.group(1).casefold().split(":")[0]
        host = host[4:] if host.startswith("www.") else host
        urls.add(url)
        hosts.add(host)
    return len(urls) >= 2 and bool(hosts & official_hosts) and bool(hosts & independent_hosts)

def _player_history_coverage(hub, teams):
    squads = _published_squads(hub, teams)
    appearance_rows = [row for row in hub.get("records") or []
                       if row.get("record_type") == "player_appearance" and _source_urls(row)]
    profiles = {}
    for row in hub.get("records") or []:
        if row.get("record_type") == "player_profile":
            data = row.get("data") or {}
            profiles[_norm(data.get("name"))] = data
    coverage, complete_by_team = {}, {}
    for team in teams:
        names = squads.get(_norm(team), [])
        team_coverage, team_complete = {}, {}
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
            count = len(matches)
            team_coverage[name] = count
            team_complete[name] = count >= 10 or _short_career_complete(profiles.get(_norm(name)), count)
        coverage[team] = team_coverage
        complete_by_team[team] = team_complete
    return squads, coverage, complete_by_team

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
                              and _norm((row.get("data") or {}).get("result")) not in {"scheduled", "upcoming", "fixture", "not started", "yet to begin", "live", "in progress", "—", "-"}})
                   for team in teams}
    form_section = next(item for item in sections if item["section"] == "team_form_last_5")
    form_section["records_by_team"] = form_counts
    form_section["complete"] = all(count >= 5 for count in form_counts.values())
    form_section["records_found"] = sum(form_counts.values())

    squads, player_coverage, player_complete = _player_history_coverage(hub, teams)
    player_section = next(item for item in sections if item["section"] == "player_histories")
    player_section["players_by_team"] = {
        team: {"published_squad_count": len(squads.get(_norm(team), [])),
               "players_with_10_histories": sum(count >= 10 for count in player_coverage.get(team, {}).values()),
               "players_with_complete_histories": sum(bool(value) for value in player_complete.get(team, {}).values()),
               "complete_by_player": player_complete.get(team, {}),
               "coverage": player_coverage.get(team, {})}
        for team in teams
    }
    player_section["complete"] = (
        all(len(squads.get(_norm(team), [])) > 0 for team in teams)
        and all(all(player_complete.get(team, {}).values()) for team in teams)
        and all(len(player_coverage.get(team, {})) == len(squads.get(_norm(team), [])) for team in teams)
    )
    player_section["records_found"] = sum(sum(v.values()) for v in player_coverage.values())

    squad_section = next(item for item in sections if item["section"] == "squads")
    squad_section["teams_found"] = {team: len(squads.get(_norm(team), [])) for team in teams}
    squad_section["complete"] = all(
        len(squads.get(_norm(team), [])) > 0
        and len({_norm(name) for name in squads.get(_norm(team), [])}) == len(squads.get(_norm(team), []))
        for team in teams
    )

    same_ground_counts = {}
    same_ground_archive_counts = {}
    same_ground_complete_by_team = {}
    same_ground_basis_by_team = {}
    same_ground_sources_by_team = {}
    cricsheet_active = (
        (hub.get("source_registry") or {}).get("cricsheet") or {}
    ).get("integration") == "active"
    cricsheet_archive_url = "https://cricsheet.org/downloads/all_json.zip"
    for team in teams:
        matches = set()
        archive_matches = set()
        source_urls_for_team = set()
        for row in hub.get("records") or []:
            if row.get("record_type") != "match" or not _source_urls(row):
                continue
            data = row.get("data") or {}
            if str(data.get("date") or "") >= target_date:
                continue
            if not _same_venue(target_venue, data.get("venue")) or not _scorecard_complete(data):
                continue
            if str(data.get("format") or "").upper() not in {"T20", "T20I", "IT20"}:
                continue
            if str(data.get("gender") or "").casefold() not in {"male", "men", "m"}:
                continue
            sides = [_norm(x) for x in re.split(r"\s+vs\.?\s+", str(data.get("teams") or ""), flags=re.I)]
            if len(sides) != 2 or _team_norm(team) not in sides:
                continue
            fingerprint = "|".join((str(data.get("match_id") or ""),
                                    _norm(data.get("date")), "|".join(sorted(sides)),
                                    _norm(data.get("venue")), _norm(data.get("score"))))
            matches.add(fingerprint)
            row_urls = _source_urls(row)
            source_urls_for_team.update(row_urls)
            if cricsheet_archive_url in row_urls:
                archive_matches.add(fingerprint)
        count = len(matches)
        archive_count = len(archive_matches)
        if count >= 5:
            team_complete = True
            basis = "five_or_more_verified_completed_matches"
        elif count > 0 and cricsheet_active and archive_count == count:
            team_complete = True
            basis = "complete_cricsheet_archive_contains_fewer_than_five"
        else:
            team_complete = False
            basis = "insufficient_verified_records_or_archive_coverage"
        same_ground_counts[team] = count
        same_ground_archive_counts[team] = archive_count
        same_ground_complete_by_team[team] = team_complete
        same_ground_basis_by_team[team] = basis
        same_ground_sources_by_team[team] = sorted(source_urls_for_team)
    sections.append({"section": "same_ground_each_team_last_5",
                     "title": "Each team's own last 5 at target venue",
                     "records_by_team": same_ground_counts,
                     "minimum_records_per_team": 5,
                     "cricsheet_archive_records_by_team": same_ground_archive_counts,
                     "complete_by_team": same_ground_complete_by_team,
                     "completeness_basis_by_team": same_ground_basis_by_team,
                     "source_urls_by_team": same_ground_sources_by_team,
                     "complete": all(same_ground_complete_by_team.values())})
    return {"target_match": target, "complete": all(item.get("complete") for item in sections),
            "sections": sections,
            "policy": "DATA ROOM scope: full published squads and every squad member history; official playing XI is not a DATA ROOM requirement."}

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
