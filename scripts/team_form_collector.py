#!/usr/bin/env python3
"""Strict canonical-team last-five form collector over validated scorecards."""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlsplit
import urllib.request

from scripts.scorecard_validation import ScorecardCache, canonicalize_url, is_scorecard_candidate
from scripts.fetch_google_discovered_venue import resolve_discovery_status
from scripts.espncricinfo_scorecard_parser import (
    cache_finalized_scorecard, validate_espncricinfo_html,
)

QUALIFYING_FORMATS = {"T20", "T20I", "IT20"}


def _canonical_https(value):
    try:
        return canonicalize_url(value)
    except (TypeError, ValueError):
        return ""


def _team_identity(value):
    if not isinstance(value, dict):
        return None
    team_id = str(value.get("team_id") or "").strip()
    slug = str(value.get("team_slug") or "").strip()
    name = str(value.get("team_name") or "").strip()
    if not team_id or not slug or not name:
        return None
    return {"team_id": team_id, "team_slug": slug, "team_name": name}


def _form_row(record, team, opponent):
    innings = record.get("innings")
    if not isinstance(innings, list) or len(innings) != 2:
        return None
    by_team = {}
    for inning in innings:
        if not isinstance(inning, dict):
            return None
        team_id = str(inning.get("team_id") or "")
        team_slug = str(inning.get("team_slug") or "")
        runs, wickets = inning.get("total_runs"), inning.get("wickets")
        if (not team_id or not team_slug or isinstance(runs, bool)
                or not isinstance(runs, int) or isinstance(wickets, bool)
                or not isinstance(wickets, int)):
            return None
        if team_id in by_team:
            return None
        by_team[team_id] = (team_slug, f"{runs}/{wickets}")
    if set(by_team) != {team["team_id"], opponent["team_id"]}:
        return None
    if by_team[team["team_id"]][0] != team["team_slug"]:
        return None
    if by_team[opponent["team_id"]][0] != opponent["team_slug"]:
        return None
    return {
        "date": record["match_date"],
        "team_id": team["team_id"], "team_slug": team["team_slug"],
        "team": team["team_name"],
        "opponent_id": opponent["team_id"],
        "opponent_slug": opponent["team_slug"],
        "opponent": opponent["team_name"],
        "score": by_team[team["team_id"]][1],
        "opponent_score": by_team[opponent["team_id"]][1],
        "result": record["match_result"],
        "format": record["match_format"], "gender": record["match_gender"],
        "match_id": str(record["match_id"]),
        "source": record["source"], "source_url": record["source_url"],
        "validation_status": record["validation_status"],
    }


def collect_last_five(records, *, teams, target_date, google_discovered_source_urls):
    """Build independent team windows; all exclusions precede sorting and slicing."""
    if not isinstance(teams, (list, tuple)) or len(teams) != 2:
        return {"status": "invalid_team_identity", "by_team": {}}
    identities = [_team_identity(team) for team in teams]
    if any(team is None for team in identities):
        return {"status": "invalid_team_identity", "by_team": {}}
    if (identities[0]["team_id"] == identities[1]["team_id"]
            or identities[0]["team_slug"] == identities[1]["team_slug"]):
        return {"status": "invalid_team_identity", "by_team": {}}
    try:
        cutoff = date.fromisoformat(str(target_date)[:10])
    except (TypeError, ValueError):
        return {"status": "invalid_target_date", "by_team": {}}

    discovered = {_canonical_https(url) for url in google_discovered_source_urls or []}
    discovered.discard("")
    validated_discovery_rows = [
        row for row in (records or [])
        if isinstance(row, dict)
        and _canonical_https(row.get("source_url")) in discovered
        and row.get("validation_status") in {"verified", "dls_verified", "excluded_no_result"}
    ]
    discovery_status = resolve_discovery_status(sorted(discovered), validated_discovery_rows)
    if discovery_status == "empty_discovery":
        return {"status": "empty_discovery", "by_team": {}}
    if discovery_status == "blocked_or_challenge":
        return {"status": "blocked_or_challenge", "by_team": {}}

    windows = {team["team_id"]: {} for team in identities}
    for record in records or []:
        if not isinstance(record, dict) or record.get("validation_status") != "verified":
            continue
        if record.get("dls_applied") is True:
            continue
        if str(record.get("match_format") or "").upper() not in QUALIFYING_FORMATS:
            continue
        if str(record.get("match_gender") or "").casefold() != "male":
            continue
        result = str(record.get("match_result") or "").strip()
        if (not result or re.search(r"\b(no result|abandoned|cancelled)\b", result, re.I)):
            continue
        try:
            match_date = date.fromisoformat(str(record.get("match_date") or "")[:10])
        except (TypeError, ValueError):
            continue
        if match_date >= cutoff:
            continue
        source_url = _canonical_https(record.get("source_url"))
        source = _canonical_https(record.get("source"))
        if not source_url or source != source_url or source_url not in discovered:
            continue
        match_teams = record.get("teams")
        if not isinstance(match_teams, list) or len(match_teams) != 2:
            continue
        parsed_identities = [_team_identity(item) for item in match_teams]
        if any(item is None for item in parsed_identities):
            continue
        if len({item["team_id"] for item in parsed_identities}) != 2:
            continue
        for team in identities:
            matching = [item for item in parsed_identities
                        if item["team_id"] == team["team_id"]
                        and item["team_slug"] == team["team_slug"]]
            if len(matching) != 1:
                continue
            opponent = next((item for item in parsed_identities
                             if item["team_id"] != team["team_id"]), None)
            if opponent is None:
                continue
            row = _form_row(record, team, opponent)
            if row is None:
                continue
            match_id = str(record.get("match_id") or "").strip()
            if match_id:
                windows[team["team_id"]].setdefault(match_id, row)

    by_team = {}
    complete = True
    for team in identities:
        ordered = sorted(windows[team["team_id"]].values(),
                         key=lambda row: (row["date"], row["match_id"]), reverse=True)
        selected = ordered[:5]
        is_complete = len(selected) == 5
        complete = complete and is_complete
        by_team[team["team_id"]] = {
            "team_id": team["team_id"], "team_slug": team["team_slug"],
            "team_name": team["team_name"], "status": "verified" if is_complete else "incomplete_sample",
            "records": selected, "qualifying_count": len(ordered),
            "required_count": 5,
        }
    return {
        "status": "verified" if complete else "incomplete_sample",
        "by_team": by_team, "discovery_status": discovery_status,
        "required_count_per_team": 5,
    }


def _fetch_scorecard_html(url):
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (compatible; CricketResearch/1.0)"}
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError(f"scorecard HTTP status {response.status}")
        return response.read().decode("utf-8", errors="strict")


def collect_from_discovered_urls(discovered_scorecard_urls, *, teams, target_date,
                                 cache: ScorecardCache, fetcher=None):
    """Fetch Google-discovered ESPN scorecards; parser validates before cache/use."""
    fetcher = fetcher or _fetch_scorecard_html
    canonical_urls = sorted({
        _canonical_https(url) for url in (discovered_scorecard_urls or [])
    } - {""})
    records = []
    for url in canonical_urls:
        host = (urlsplit(url).hostname or "").casefold()
        if not is_scorecard_candidate(url) or not host.endswith("espncricinfo.com"):
            continue
        cached = cache.get(url)
        try:
            html = cached["body"] if cached else fetcher(url)
            if not isinstance(html, str) or not html.strip():
                continue
            record = validate_espncricinfo_html(html, url)
            records.append(record)
            if record.get("validation_status") in ScorecardCache.PERMANENT_STATUSES:
                cache_finalized_scorecard(cache, html, url, record)
        except Exception:
            continue
    result = collect_last_five(
        records, teams=teams, target_date=target_date,
        google_discovered_source_urls=canonical_urls,
    )
    result["candidate_url_count"] = len(canonical_urls)
    result["retrieved_scorecard_count"] = len(records)
    return result
