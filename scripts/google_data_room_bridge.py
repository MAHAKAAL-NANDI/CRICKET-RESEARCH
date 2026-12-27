#!/usr/bin/env python3
"""Import strictly validated Google-discovered ESPN scorecards into DATA ROOM.

Google results are URL discovery hints only. Venue identity is read exclusively
from data/fixture.json target_match.venue_id and target_match.venue_slug.
"""
from __future__ import annotations

import html
import json
import os
import re
import tempfile
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

# Direct execution (`python scripts/google_data_room_bridge.py`) puts the
# scripts directory, not the repository root, on sys.path. Ensure package
# imports resolve identically in Actions and local module execution.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in __import__('sys').path:
    __import__('sys').path.insert(0, str(ROOT))

from scripts.scorecard_validation import ScorecardCache, canonicalize_url
from scripts.venue_scorecard_collector import collect_from_discovered_urls

FIXTURE_PATH = Path(os.environ.get("CRICKET_FIXTURE_PATH", ROOT / "data/fixture.json"))
RESEARCH_PATH = Path(os.environ.get("CRICKET_RESEARCH_PATH", ROOT / "data/research.json"))
CACHE_PATH = Path(os.environ.get("CRICKET_SCORECARD_CACHE_PATH", ROOT / "data/scorecard-cache.sqlite"))
GOOGLE_HOSTS = {"google.com", "www.google.com"}
ESPN_ROOT = "espncricinfo.com"
QUALIFYING_FORMATS = {"T20", "T20I", "IT20"}
EXCLUDED_RESULT = re.compile(r"\b(DLS|Duckworth|revised target|no result|abandoned|washed out|cancelled)\b", re.I)


class DiscoveryError(RuntimeError):
    pass


class _AnchorParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._href = None

    def handle_starttag(self, tag, attrs):
        if tag.casefold() == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def canonical_scorecard_url(href: str) -> str:
    """Unwrap Google links and accept only HTTPS ESPNcricinfo full scorecards."""
    href = html.unescape(str(href))
    if not href:
        return ""
    candidate = href
    parsed = urlsplit(candidate)
    if not parsed.scheme and not parsed.netloc:
        candidate = urllib.parse.urljoin("https://www.google.com", candidate)
        parsed = urlsplit(candidate)
    host = (parsed.hostname or "").casefold().rstrip(".")
    if host in GOOGLE_HOSTS and parsed.path == "/url":
        query = parse_qs(parsed.query)
        candidate = (query.get("q") or query.get("url") or [""])[0]
        parsed = urlsplit(candidate)
        host = (parsed.hostname or "").casefold().rstrip(".")
    if parsed.scheme.casefold() != "https" or not host:
        return ""
    if parsed.username or parsed.password or parsed.port not in (None, 443):
        return ""
    if not (host == ESPN_ROOT or host.endswith("." + ESPN_ROOT)):
        return ""
    if not re.search(r"/full-scorecard/?$", parsed.path, re.I):
        return ""
    try:
        canonical = canonicalize_url(candidate)
    except (TypeError, ValueError):
        return ""
    canonical_host = (urlsplit(canonical).hostname or "").casefold()
    if not (canonical_host == ESPN_ROOT or canonical_host.endswith("." + ESPN_ROOT)):
        return ""
    return canonical


def _google_search_html(query: str) -> str:
    url = "https://www.google.com/search?" + urllib.parse.urlencode({"q": query, "num": "100"})
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CricketResearch/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise DiscoveryError(f"Google search returned HTTP {response.status}")
        return response.read().decode("utf-8", errors="replace")


def discover_scorecard_urls(venue: str, target_date: str, searcher=None) -> list[str]:
    """Discover candidate URLs only; never parse or import search snippets."""
    searcher = searcher or _google_search_html
    queries = [
        f'site:espncricinfo.com/series/ "{venue}" "full scorecard" T20',
        f'site:espncricinfo.com "{venue}" "full-scorecard" T20 {target_date[:4]}',
    ]
    found = set()
    for query in queries:
        body = searcher(query)
        lowered = body.casefold()
        if any(term in lowered for term in (
            "our systems have detected unusual traffic", "unusual traffic from your computer",
            "before you continue to google", "recaptcha", "g-recaptcha", "captcha",
        )):
            raise DiscoveryError("Google returned a consent/CAPTCHA challenge")
        parser = _AnchorParser()
        parser.feed(body)
        found.update(url for href in parser.links if (url := canonical_scorecard_url(href)))
    return sorted(found)


def _venue_identity(fixture: dict) -> tuple[dict | None, str]:
    target = fixture.get("target_match") if isinstance(fixture, dict) else None
    target = target if isinstance(target, dict) else {}
    venue_id = target.get("venue_id")
    venue_slug = target.get("venue_slug")
    if not str(venue_id or "").strip() or not str(venue_slug or "").strip():
        return None, "missing_venue_identity"
    venue_id, venue_slug = str(venue_id).strip(), str(venue_slug).strip()
    if not re.fullmatch(r"[1-9][0-9]*", venue_id) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", venue_slug):
        return None, "invalid_venue_identity"
    return {"venue_id": venue_id, "venue_slug": venue_slug}, ""


def _fixture_key(target: dict) -> str:
    if not isinstance(target, dict):
        return ""
    return "|".join(
        str(target.get(key) or "").strip()
        for key in ("team_1", "team_2", "date", "venue", "format")
    )


def _importable_records(records, identity: dict, target_date: str) -> list[dict]:
    try:
        cutoff = date.fromisoformat(str(target_date)[:10])
    except (TypeError, ValueError):
        return []
    accepted = []
    for row in records or []:
        if not isinstance(row, dict) or row.get("validation_status") != "verified":
            continue
        if str(row.get("venue_id") or "") != identity["venue_id"]:
            continue
        if str(row.get("venue_slug") or "") != identity["venue_slug"]:
            continue
        match_format = str(row.get("match_format") or row.get("format") or "").upper()
        gender = str(row.get("match_gender") or row.get("gender") or "").casefold()
        if match_format not in QUALIFYING_FORMATS or gender != "male":
            continue
        if row.get("dls_applied") is True:
            continue
        source_url = str(row.get("source_url") or "").strip()
        if source_url:
            canonical_source = canonical_scorecard_url(source_url)
            if not canonical_source:
                continue
            source = str(row.get("source") or "").strip()
            if source and canonical_scorecard_url(source) != canonical_source:
                continue
        result = str(row.get("match_result") or row.get("result") or row.get("result_text") or "").strip()
        if not result or EXCLUDED_RESULT.search(result):
            continue
        raw_date = row.get("match_date") or row.get("date")
        try:
            match_date = date.fromisoformat(str(raw_date)[:10])
        except (TypeError, ValueError):
            continue
        if match_date >= cutoff:
            continue
        accepted.append(dict(row))
    return accepted


def _record_key(row: dict) -> tuple[str, str] | None:
    match_id = str(row.get("match_id") or "").strip()
    source_url = str(row.get("source_url") or "").strip()
    return (match_id, source_url) if match_id and source_url else None


def _merge_by_match(existing, incoming):
    merged = {}
    for row in list(existing or []) + list(incoming or []):
        if not isinstance(row, dict):
            continue
        key = _record_key(row)
        if key:
            merged[key] = row
    return list(merged.values())


def _append_unique_records(existing, incoming):
    merged, seen = [], set()
    for row in list(existing or []) + list(incoming or []):
        if not isinstance(row, dict):
            continue
        marker = json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if marker not in seen:
            seen.add(marker)
            merged.append(row)
    return merged


def _revalidate_existing_canonical(existing_rows, provenance_records, identity, target_date):
    provenance_by_key = {
        key: row for row in (provenance_records or [])
        if isinstance(row, dict) and (key := _record_key(row))
    }
    retained = []
    for row in existing_rows or []:
        if not isinstance(row, dict):
            continue
        key = _record_key(row)
        provenance = provenance_by_key.get(key) if key else None
        candidate = provenance if provenance is not None else row
        if _importable_records([candidate], identity, target_date):
            retained.append(row)
    return retained[:10]


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def run_bridge(fixture_path=FIXTURE_PATH, research_path=RESEARCH_PATH,
               cache_path=CACHE_PATH, *, searcher=None, fetcher=None) -> dict:
    """Run against explicit paths; callers can supply isolated synthetic paths."""
    fixture_path, research_path, cache_path = map(Path, (fixture_path, research_path, cache_path))
    if not fixture_path.is_file():
        return {"status": "missing_fixture", "exit_code": 2}
    try:
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"status": "invalid_fixture", "exit_code": 2}
    identity, identity_error = _venue_identity(fixture)
    if identity_error:
        return {"status": identity_error, "exit_code": 2}

    target = fixture.get("target_match") or {}
    try:
        date.fromisoformat(str(target.get("date") or "")[:10])
    except (TypeError, ValueError):
        return {"status": "invalid_target_date", "exit_code": 2}
    if not research_path.is_file():
        return {"status": "missing_research", "exit_code": 2}
    try:
        research = json.loads(research_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"status": "invalid_research", "exit_code": 2}
    if not isinstance(research, dict):
        return {"status": "invalid_research", "exit_code": 2}
    research_target = research.get("target_match") or {}
    if _fixture_key(target) != _fixture_key(research_target):
        return {"status": "fixture_mismatch", "exit_code": 2}

    try:
        urls = discover_scorecard_urls(str(target.get("venue") or ""), str(target.get("date") or ""), searcher)
        cache = ScorecardCache(cache_path)
        collected = collect_from_discovered_urls(
            urls, venue_id=identity["venue_id"], venue_slug=identity["venue_slug"],
            target_date=str(target.get("date") or ""), cache=cache, fetcher=fetcher,
        )
    except Exception as exc:
        return {"status": "google_or_collection_failure", "error": str(exc), "exit_code": 2}

    raw_records = collected.get("scorecard_records") or []
    accepted = _importable_records(raw_records, identity, str(target.get("date") or ""))
    accepted_keys = {key for row in accepted if (key := _record_key(row))}
    accepted_missing_id = [row for row in accepted if _record_key(row) is None]
    imported_with_ids = [row for row in accepted if _record_key(row) is not None]
    imported_missing_ids = accepted_missing_id

    prior_raw = research.get("google_scorecard_records") or []
    prior_missing = research.get("google_scorecard_records_missing_identifiers") or []
    all_raw = _merge_by_match(prior_raw, imported_with_ids)
    all_missing = _append_unique_records(prior_missing, imported_missing_ids)
    canonical_existing = _revalidate_existing_canonical(
        research.get("venue_last_10_matches") or [], prior_raw, identity,
        str(target.get("date") or ""),
    )
    new_venue_rows = [
        row for row in (collected.get("records") or [])
        if isinstance(row, dict) and _record_key(row)
        and str(row.get("venue_id") or "") == identity["venue_id"]
        and str(row.get("venue_slug") or "") == identity["venue_slug"]
    ]
    merged_venue = _merge_by_match(canonical_existing, new_venue_rows)
    venue_rows = sorted(
        merged_venue, key=lambda row: str(row.get("date") or row.get("match_date") or ""),
        reverse=True,
    )[:10]
    qualifying_records = collected.get("qualifying_records") or collected.get("records") or []
    matched_venue_keys = {_record_key(row) for row in qualifying_records if _record_key(row)}
    missing_venue_rows = len(accepted_keys - matched_venue_keys) + len(accepted_missing_id)

    research["google_scorecard_records"] = all_raw
    research["google_scorecard_records_missing_identifiers"] = all_missing
    research["google_discovered_scorecard_urls"] = urls
    research["google_scorecard_import"] = {
        "status": "imported_partial_canonical" if missing_venue_rows else (
            "ok" if accepted else "no_validated_matches"
        ),
        "imported_count": len(accepted),
        "accepted_missing_id_count": len(accepted_missing_id),
        "missing_venue_row_count": missing_venue_rows,
        "canonical_import_complete": bool(accepted) and missing_venue_rows == 0,
        "candidate_url_count": collected.get("candidate_url_count", len(urls)),
        "retrieved_scorecard_count": collected.get("retrieved_scorecard_count", len(raw_records)),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    research["venue_last_10_matches"] = venue_rows
    if collected.get("ground_stats") is not None and len(venue_rows) == 10:
        research["ground_stats"] = collected["ground_stats"]
    _atomic_write_json(research_path, research)
    status = research["google_scorecard_import"]["status"]
    return {"status": status, "exit_code": 0 if status == "ok" else 1,
            **research["google_scorecard_import"]}


def main() -> int:
    result = run_bridge()
    print(json.dumps(result, sort_keys=True))
    return int(result.get("exit_code", 2))


if __name__ == "__main__":
    raise SystemExit(main())

