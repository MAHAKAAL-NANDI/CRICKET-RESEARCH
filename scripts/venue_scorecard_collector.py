#!/usr/bin/env python3
"""Strict exact-ground last-ten collector over individually validated scorecards."""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlsplit
import urllib.request

from scripts.scorecard_validation import ScorecardCache, canonicalize_url, is_scorecard_candidate
from scripts.fetch_google_discovered_venue import resolve_discovery_status
from scripts.validate_research_ready import derive_ground_stats
from scripts.venue_names import canonical_ground
from scripts.espncricinfo_scorecard_parser import (
    cache_finalized_scorecard, validate_espncricinfo_html,
)

QUALIFYING_FORMATS = {"T20", "T20I", "IT20"}


def _canonical_https(value):
    try:
        return canonicalize_url(value)
    except (TypeError, ValueError):
        return ""


def _to_venue_row(record):
    innings = record.get("innings")
    if not isinstance(innings, list) or len(innings) != 2:
        return None
    teams, scores = [], []
    for inning in innings:
        if not isinstance(inning, dict):
            return None
        team = str(inning.get("team") or "").strip()
        runs, wickets = inning.get("total_runs"), inning.get("wickets")
        if not team or isinstance(runs, bool) or not isinstance(runs, int):
            return None
        if isinstance(wickets, bool) or not isinstance(wickets, int):
            return None
        teams.append(team)
        scores.append(f"{runs}/{wickets}")
    if len(set(teams)) != 2:
        return None
    return {
        "date": record["match_date"], "teams": " vs ".join(teams),
        "score": " vs ".join(scores), "result": record["match_result"],
        "venue_id": record["venue_id"], "venue_slug": record["venue_slug"],
        "venue": record["venue_name"], "format": record["match_format"],
        "gender": record["match_gender"], "source": record["source"],
        "source_url": record["source_url"], "match_id": record["match_id"],
        "validation_status": record["validation_status"],
    }


def collect_last_ten(records, *, venue_id, venue_slug, target_date,
                     google_discovered_source_urls, venue_name=""):
    """Apply exclusions before slicing, matching exact provider IDs or canonical venue aliases."""
    numeric_venue_id = bool(re.fullmatch(r"[1-9][0-9]*", str(venue_id or "")))
    if numeric_venue_id:
        if not venue_slug:
            return {"status": "invalid_venue_identity", "records": [], "ground_stats": None}
    elif venue_id or venue_slug:
        # Human-readable legacy aliases may be supplied as a pair, but they
        # are discarded: matching is by canonical ground name only.
        if (not venue_id or not venue_slug or not venue_name
                or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", str(venue_slug))):
            return {"status": "invalid_venue_identity", "records": [], "ground_stats": None}
        venue_id, venue_slug = "", ""
    elif not venue_name:
        return {"status": "invalid_venue_identity", "records": [], "ground_stats": None}
    try:
        cutoff = date.fromisoformat(str(target_date)[:10])
    except (TypeError, ValueError):
        return {"status": "invalid_target_date", "records": [], "ground_stats": None}

    discovered = {_canonical_https(url) for url in google_discovered_source_urls or []}
    discovered.discard("")
    validated_discovery_rows = [
        row for row in (records or [])
        if isinstance(row, dict)
        and _canonical_https(row.get("source_url")) in discovered
        and row.get("validation_status") in {"verified", "dls_verified", "excluded_no_result"}
    ]
    discovery_status = resolve_discovery_status(
        sorted(discovered), validated_discovery_rows
    )
    if discovery_status == "empty_discovery":
        return {"status": "empty_discovery", "records": [], "ground_stats": None}
    if discovery_status == "blocked_or_challenge":
        return {"status": "blocked_or_challenge", "records": [], "ground_stats": None}

    qualifying = {}
    for record in records or []:
        if not isinstance(record, dict) or record.get("validation_status") != "verified":
            continue
        if record.get("dls_applied") is True:
            continue
        if str(record.get("match_format") or "").upper() not in QUALIFYING_FORMATS:
            continue
        if str(record.get("match_gender") or "").casefold() != "male":
            continue
        if numeric_venue_id:
            if str(record.get("venue_id") or "") != str(venue_id):
                continue
            if str(record.get("venue_slug") or "") != str(venue_slug):
                continue
        elif canonical_ground(record.get("venue_name")) != canonical_ground(venue_name):
            continue
        result = str(record.get("match_result") or "").strip()
        if not result or re.search(r"\b(no result|abandoned|cancelled)\b", result, re.I):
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
        row = _to_venue_row(record)
        match_id = str(record.get("match_id") or "")
        if row is not None and match_id:
            qualifying.setdefault(match_id, row)

    ordered = sorted(qualifying.values(),
                     key=lambda row: (row["date"], row["match_id"]), reverse=True)
    if len(ordered) < 10:
        return {"status": "incomplete_sample", "records": ordered[:10],
                "qualifying_records": ordered, "ground_stats": None,
                "qualifying_count": len(ordered), "required_count": 10,
                "discovery_status": discovery_status}

    selected = ordered[:10]
    metrics, reason = derive_ground_stats(selected)
    if metrics is None:
        return {"status": "invalid_ground_metrics", "records": selected,
                "ground_stats": None, "reason": reason,
                "qualifying_count": len(ordered)}
    return {"status": "verified", "records": selected,
            "qualifying_records": ordered, "ground_stats": metrics,
            "qualifying_count": len(ordered),
            "required_count": 10, "venue_id": str(venue_id),
            "venue_slug": str(venue_slug), "discovery_status": discovery_status}

def _fetch_scorecard_html(url):
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (compatible; CricketResearch/1.0)"}
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError(f"scorecard HTTP status {response.status}")
        return response.read().decode("utf-8", errors="strict")


def collect_from_discovered_urls(discovered_scorecard_urls, *, venue_id,
                                 venue_slug, target_date, cache: ScorecardCache,
                                 fetcher=None, venue_name=""):
    """Retrieve Google-discovered ESPN scorecards, validate, cache, then gate sample.

    Search results are URL candidates only. The parser validates every fetched
    page before its record can be considered by collect_last_ten.
    """
    fetcher = fetcher or _fetch_scorecard_html
    canonical_urls = sorted({
        _canonical_https(url) for url in (discovered_scorecard_urls or [])
    } - {""})
    records = []
    for url in canonical_urls:
        parsed_url = urlsplit(url)
        host = (parsed_url.hostname or "").casefold()
        if not is_scorecard_candidate(url) or not any(host == root or host.endswith("." + root) for root in ("espncricinfo.com", "cricinfo.com")):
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
            # One unavailable or malformed candidate must not prevent other
            # discovered scorecards from being independently validated.
            continue
    result = collect_last_ten(
        records, venue_id=venue_id, venue_slug=venue_slug,
        target_date=target_date, google_discovered_source_urls=canonical_urls,
        venue_name=venue_name,
    )
    result["candidate_url_count"] = len(canonical_urls)
    result["retrieved_scorecard_count"] = len(records)
    # Preserve raw validated provenance for the Google-to-DATA ROOM bridge.
    # The display panel remains the independently filtered last-ten summary.
    result["scorecard_records"] = records
    return result
