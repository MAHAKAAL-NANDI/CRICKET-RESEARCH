#!/usr/bin/env python3
"""Import strictly validated Google-discovered ESPN scorecards into GOOGLE IT.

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

# Direct execution (`python scripts/google_it_bridge.py`) puts the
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


def discover_scorecard_urls(venue: str, target_date: str, searcher=None,
                           team_names=()) -> list[str]:
    """Discover exact-venue scorecards first, then H2H and team-form candidates.

    Google output is only a URL hint. Every candidate is fetched and validated
    before it can contribute statistics to any report panel.
    """
    searcher = searcher or _google_search_html
    year = str(target_date or "")[:4]
    teams = [str(name or "").strip() for name in team_names if str(name or "").strip()]
    # Fill the report's most constrained gap first: exact-ground scorecards.
    # Team/H2H queries follow only after venue discovery has had priority.
    queries = [
        f'site:espncricinfo.com/series/ "{venue}" "full scorecard" T20',
        f'site:espncricinfo.com "{venue}" "full-scorecard" T20 {year}',
        f'site:espncricinfo.com "{venue}" "T20" "innings" "result"',
    ]
    for team in teams[:2]:
        queries.extend([
            f'site:espncricinfo.com/series/ "{team}" "{venue}" "full scorecard" T20',
            f'site:espncricinfo.com "{team}" "{venue}" "full-scorecard" T20',
            f'site:espncricinfo.com/series/ "{team}" "full scorecard" T20',
            f'site:espncricinfo.com "{team}" "full-scorecard" T20 {year}',
        ])
    if len(teams) == 2:
        queries.append(
            f'site:espncricinfo.com/series/ "{teams[0]}" "{teams[1]}" "full scorecard" T20'
        )
    found, seen = [], set()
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
        for href in parser.links:
            url = canonical_scorecard_url(href)
            if url and url not in seen:
                seen.add(url)
                found.append(url)
                if len(found) >= 60:
                    return found
    return found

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


def _derive_venue_identity_from_scorecards(records, target_venue, minimum_matches=2):
    """Derive ESPN's exact ground ID/slug only from multiple validated scorecards.

    The fixture may contain a sponsor name but no ESPN venue ID. We only infer
    identity when at least two distinct validated scorecards independently
    expose the same structured ground ID/slug and canonical venue name.
    """
    from scripts.venue_names import canonical_ground

    expected_ground = canonical_ground(target_venue)
    if not expected_ground:
        return None
    matches = {}
    for row in records or []:
        if not isinstance(row, dict):
            continue
        if row.get("validation_status") not in {"verified", "dls_verified", "excluded_no_result"}:
            continue
        ground_id = str(row.get("venue_id") or "").strip()
        ground_slug = str(row.get("venue_slug") or "").strip()
        ground_name = canonical_ground(row.get("venue_name") or "")
        match_id = str(row.get("match_id") or "").strip()
        if not ground_id or not re.fullmatch(r"[1-9][0-9]*", ground_id):
            continue
        if not ground_slug or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", ground_slug):
            continue
        if not match_id or ground_name != expected_ground:
            continue
        matches.setdefault((ground_id, ground_slug), set()).add(match_id)
    if len(matches) != 1:
        return None
    (ground_id, ground_slug), match_ids = next(iter(matches.items()))
    if len(match_ids) < int(minimum_matches):
        return None
    return {"venue_id": ground_id, "venue_slug": ground_slug}


def _fixture_key(target: dict) -> str:
    if not isinstance(target, dict):
        return ""
    return "|".join(
        str(target.get(key) or "").strip()
        for key in ("team_1", "team_2", "date", "venue", "format")
    )


def _importable_records(records, identity: dict, target_date: str, gender_target="male") -> list[dict]:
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
        row_gender = str(row.get("match_gender") or row.get("gender") or "").casefold()
        if match_format not in QUALIFYING_FORMATS or row_gender != str(gender_target or "").casefold():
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


def _revalidate_existing_canonical(existing_rows, provenance_records, identity, target_date, gender="male"):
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
        if _importable_records([candidate], identity, target_date, gender):
            retained.append(row)
    return retained[:10]


def _verified_primary_venue_rows(existing_rows, target):
    """Keep independently sourced scorecards; Google discovery must never erase them."""
    from scripts.fetch_fenstats_venue import is_exact_ground_t20, innings_within_t20_limit
    from scripts.venue_names import target_match_gender

    gender = target_match_gender(target)
    target_date = str(target.get("date") or "")
    target_venue = str(target.get("venue") or "")
    retained = []
    for row in existing_rows or []:
        if not isinstance(row, dict) or row.get("google_discovered") is True:
            continue
        date_text = str(row.get("date") or "")
        source = str(row.get("source_url") or row.get("source") or "")
        source_host = (urlsplit(source).hostname or "").casefold()
        # ESPN full-scorecard rows discovered by Google must be revalidated
        # against google_scorecard_records, not admitted as primary evidence.
        if source_host == ESPN_ROOT or source_host.endswith("." + ESPN_ROOT):
            continue
        if (not date_text or not target_date or date_text >= target_date
                or not source.startswith("https://")
                or not row.get("match_id")
                or not all(row.get(key) for key in ("teams", "score", "result", "venue", "format", "gender"))):
            continue
        if str(row.get("format") or "").upper() not in QUALIFYING_FORMATS:
            continue
        if str(row.get("gender") or "").casefold() != gender:
            continue
        if EXCLUDED_RESULT.search(str(row.get("result") or "")):
            continue
        if not is_exact_ground_t20(row, target_venue, gender):
            continue
        if not innings_within_t20_limit(row.get("score")):
            continue
        sides = re.split(r"\s+vs\s+", str(row.get("teams") or ""), maxsplit=1, flags=re.I)
        scores = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
        if len(sides) != 2 or len(scores) != 2:
            continue
        if not all(re.match(r"^\s*\d+", part) for part in scores):
            continue
        retained.append(dict(row))
    return retained


def _merge_venue_rows(*groups):
    """Deduplicate verified scorecards across providers without requiring Google IDs."""
    merged = {}
    for row in (item for group in groups for item in (group or [])):
        if not isinstance(row, dict):
            continue
        date_text = str(row.get("date") or row.get("match_date") or "")
        sides = tuple(sorted(" ".join(part.casefold().split()) for part in
                             re.split(r"\s+vs\s+", str(row.get("teams") or ""), flags=re.I)))
        totals = tuple(sorted(re.findall(r"^\s*(\d+)", part)[0] for part in
                              re.split(r"\s+vs\s+", str(row.get("score") or ""), flags=re.I)
                              if re.findall(r"^\s*(\d+)", part)))
        if date_text and len(sides) == 2 and len(totals) == 2:
            merged.setdefault((date_text, sides, totals), row)
    return sorted(merged.values(), key=lambda row: str(row.get("date") or row.get("match_date") or ""), reverse=True)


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


def _scorecard_panel_row(record: dict, gender="male") -> dict | None:
    """Convert a validated two-innings scorecard into shared panel evidence."""
    if not isinstance(record, dict) or record.get("validation_status") != "verified":
        return None
    if record.get("dls_applied") is True:
        return None
    if str(record.get("match_format") or "").upper() not in QUALIFYING_FORMATS:
        return None
    if str(record.get("match_gender") or "").casefold() != str(gender or "").casefold():
        return None
    try:
        match_date = date.fromisoformat(str(record.get("match_date") or "")[:10])
    except (TypeError, ValueError):
        return None
    innings = record.get("innings")
    if not isinstance(innings, list) or len(innings) != 2:
        return None
    teams, scores = [], []
    for inning in innings:
        if not isinstance(inning, dict):
            return None
        team = str(inning.get("team") or "").strip()
        runs, wickets = inning.get("total_runs"), inning.get("wickets")
        balls = inning.get("legal_balls")
        if not team or isinstance(runs, bool) or not isinstance(runs, int):
            return None
        if isinstance(wickets, bool) or not isinstance(wickets, int):
            return None
        if isinstance(balls, bool) or not isinstance(balls, int) or balls <= 0:
            return None
        overs = f"{balls // 6}.{balls % 6}"
        teams.append(team)
        scores.append(f"{runs}/{wickets} ({overs})")
    source_url = str(record.get("source_url") or "").strip()
    match_id = str(record.get("match_id") or "").strip()
    result = str(record.get("match_result") or "").strip()
    if len(set(teams)) != 2 or not source_url.startswith("https://") or not match_id or not result:
        return None
    if EXCLUDED_RESULT.search(result):
        return None
    return {
        "date": match_date.isoformat(), "teams": " vs ".join(teams),
        "score": " vs ".join(scores), "result": result,
        "venue": str(record.get("venue_name") or ""),
        "format": str(record.get("match_format") or "").upper(),
        "gender": str(gender).casefold(), "source": source_url, "source_url": source_url,
        "match_id": match_id,
    }


def _panel_row_key(row: dict):
    sides = [part.strip() for part in re.split(r"\s+vs\s+", str(row.get("teams") or ""), flags=re.I)]
    if len(sides) != 2 and row.get("team") and row.get("opponent"):
        sides = [str(row.get("team")).strip(), str(row.get("opponent")).strip()]
    score_parts = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
    if len(score_parts) != 2 and row.get("opponent_score"):
        score_parts = [str(row.get("score") or ""), str(row.get("opponent_score") or "")]
    totals = []
    for part in score_parts:
        match = re.match(r"\s*(\d+)", part)
        if match:
            totals.append(match.group(1))
    if len(sides) == 2 and len(totals) == 2 and row.get("date"):
        return ("match", str(row.get("date")),
                tuple(sorted(" ".join(side.casefold().split()) for side in sides)),
                tuple(sorted(totals)))
    match_id = str(row.get("match_id") or "").strip()
    if match_id:
        return ("id", match_id)
    return ("score", str(row.get("date") or ""), str(row.get("teams") or ""),
            str(row.get("score") or ""))


def _merge_recent_rows(existing, incoming, limit=5):
    unique = {}
    for row in list(existing or []) + list(incoming or []):
        if not isinstance(row, dict) or not row.get("date") or not str(row.get("source") or "").startswith("https://"):
            continue
        key = _panel_row_key(row)
        prior = unique.setdefault(key, dict(row))
        if prior is not row:
            for field, value in row.items():
                if prior.get(field) in (None, "", [], {}) and value not in (None, "", [], {}):
                    prior[field] = value
    return sorted(unique.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:limit]


def _team_form_row(row: dict, team: str, gender="male") -> dict | None:
    sides = [part.strip() for part in re.split(r"\s+vs\s+", str(row.get("teams") or ""), flags=re.I)]
    if len(sides) != 2:
        return None
    normalized = [" ".join(side.casefold().split()) for side in sides]
    wanted = " ".join(str(team or "").casefold().split())
    if wanted not in normalized:
        return None
    own_index = normalized.index(wanted)
    other_index = 1 - own_index
    scores = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
    if len(scores) != 2:
        return None
    result_text = str(row.get("result") or "")
    result_lower = result_text.casefold()
    if "tied" in result_lower or re.search(r"\btie\b", result_lower):
        result = "Tied"
    elif "won" in result_lower:
        winner = result_lower.split(" won", 1)[0].strip()
        other = normalized[other_index]
        if winner == wanted:
            result = "Won"
        elif winner == other:
            result = "Lost"
        else:
            own_runs = re.match(r"\s*(\d+)", scores[own_index])
            opponent_runs = re.match(r"\s*(\d+)", scores[other_index])
            if not own_runs or not opponent_runs or own_runs.group(1) == opponent_runs.group(1):
                return None
            result = "Won" if int(own_runs.group(1)) > int(opponent_runs.group(1)) else "Lost"
    else:
        return None
    return {
        "date": row["date"], "team": team, "opponent": sides[other_index],
        "score": scores[own_index], "opponent_score": scores[other_index],
        "result": result, "venue": row.get("venue") or "",
        "format": row.get("format") or "", "gender": str(gender).casefold(),
        "source": row["source"], "source_url": row["source"],
        "match_id": row["match_id"],
    }


def _merge_google_panels(research: dict, raw_records, target: dict) -> dict:
    from scripts.venue_names import target_match_gender
    gender = target_match_gender(target)
    target_date = str(target.get("date") or "")
    try:
        cutoff = date.fromisoformat(target_date[:10])
    except ValueError:
        return {"h2h_count": 0, "team_form_counts": {}}
    target_teams = [str(target.get("team_1") or "").strip(),
                    str(target.get("team_2") or "").strip()]
    candidates = []
    for raw in raw_records or []:
        row = _scorecard_panel_row(raw, gender)
        if not row:
            continue
        if date.fromisoformat(row["date"]) >= cutoff:
            continue
        candidates.append(row)

    h2h_rows = []
    expected = {" ".join(name.casefold().split()) for name in target_teams}
    if len(expected) == 2 and all(target_teams):
        for row in candidates:
            sides = {" ".join(side.casefold().split())
                     for side in re.split(r"\s+vs\s+", row["teams"], flags=re.I)}
            if sides == expected:
                h2h_rows.append(row)
    research["h2h_last_5"] = _merge_recent_rows(
        research.get("h2h_last_5") or [], h2h_rows, 5
    )

    forms = research.get("team_last_5") or {}
    counts = {}
    for team in target_teams:
        if not team:
            continue
        additions = [item for row in candidates
                     if (item := _team_form_row(row, team, gender)) is not None]
        forms[team] = _merge_recent_rows(forms.get(team) or [], additions, 5)
        counts[team] = len(forms[team])
    research["team_last_5"] = forms
    return {"h2h_count": len(research["h2h_last_5"]),
            "team_form_counts": counts, "candidate_scorecards": len(candidates)}


def _merge_google_same_ground(research: dict, venue_records, target: dict,
                               venue_identity: dict) -> dict:
    """Use validated venue scorecards to fill audited per-team same-ground rows.

    Google search results cannot prove exhaustive coverage. This helper preserves
    the independent ground-index audit and marks the panel verified only when
    its per-team audited counts exactly reconcile with retained scorecards.
    """
    from scripts.venue_names import canonical_ground, target_match_gender
    gender = target_match_gender(target)
    same = dict(research.get("same_ground_last_5") or {})
    existing = same.get("by_team") or {}
    coverage = same.get("coverage_by_team") or {}
    coverage_url = str(same.get("coverage_source_url") or "")
    coverage_path = urlsplit(coverage_url).path.casefold()
    identity_slug = str(venue_identity.get("venue_slug") or "").casefold()
    target_slug = re.sub(r"[^a-z0-9]+", "-", canonical_ground(target.get("venue") or "")).strip("-")
    coverage_ground_matches = bool(
        (identity_slug and identity_slug in coverage_path)
        or (target_slug and target_slug in coverage_path)
    )
    target_teams = [str(target.get("team_1") or "").strip(),
                    str(target.get("team_2") or "").strip()]
    audit_ok = (
        same.get("coverage_complete") is True
        and coverage_url.startswith("https://")
        and coverage_ground_matches
        and len(target_teams) == 2 and all(target_teams)
    )
    additions = {team: [] for team in target_teams}
    for raw in venue_records or []:
        if (str(raw.get("venue_id") or "") != str(venue_identity.get("venue_id") or "")
                or str(raw.get("venue_slug") or "") != str(venue_identity.get("venue_slug") or "")):
            continue
        row = _scorecard_panel_row(raw, gender)
        if not row:
            continue
        sides = [part.strip() for part in re.split(r"\s+vs\s+", row["teams"], flags=re.I)]
        normalized = [" ".join(side.casefold().split()) for side in sides]
        if len(sides) != 2:
            continue
        for team in target_teams:
            wanted = " ".join(team.casefold().split())
            if wanted not in normalized:
                continue
            opponent_index = 1 - normalized.index(wanted)
            additions[team].append({
                **row, "team": team, "opponent": sides[opponent_index],
            })
    merged_by_team = {}
    for team in target_teams:
        merged = _merge_recent_rows(existing.get(team) or [], additions.get(team) or [], 1000)
        try:
            expected_count = coverage.get(team)
        except AttributeError:
            expected_count = None
        if (not isinstance(expected_count, int) or isinstance(expected_count, bool)
                or expected_count < 1 or expected_count > 5):
            audit_ok = False
            merged_by_team[team] = merged[:5]
        else:
            if len(merged) != expected_count:
                audit_ok = False
            merged_by_team[team] = merged[:expected_count]
    same["by_team"] = merged_by_team
    same["verified"] = bool(audit_ok)
    research["same_ground_last_5"] = same
    return {
        "verified": bool(audit_ok),
        "coverage_by_team": {
            team: len(merged_by_team.get(team) or []) for team in target_teams
        },
    }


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
    # Venue identity is required only for exact-ground imports. It must not
    # suppress Google scorecard validation for independent H2H/team-form panels.
    identity, identity_error = _venue_identity(fixture)

    target = fixture.get("target_match") or {}
    from scripts.venue_names import target_match_gender
    gender = target_match_gender(target)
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
        urls = discover_scorecard_urls(str(target.get("venue") or ""), str(target.get("date") or ""), searcher,
                                       [target.get("team_1"), target.get("team_2")])
        cache = ScorecardCache(cache_path)
        collected = collect_from_discovered_urls(
            urls, venue_id=(identity or {}).get("venue_id"),
            venue_slug=(identity or {}).get("venue_slug"),
            target_date=str(target.get("date") or ""), cache=cache, fetcher=fetcher,
            gender=gender,
        )
    except Exception as exc:
        return {"status": "google_or_collection_failure", "error": str(exc), "exit_code": 2}

    raw_records = collected.get("scorecard_records") or []
    if identity is None:
        inferred_identity = _derive_venue_identity_from_scorecards(
            raw_records, str(target.get("venue") or ""), minimum_matches=2,
        )
        if inferred_identity:
            identity = inferred_identity
            identity_error = ""
            target["venue_id"] = identity["venue_id"]
            target["venue_slug"] = identity["venue_slug"]
            fixture["target_match"] = target
            _atomic_write_json(fixture_path, fixture)
            research_target = dict(research_target)
            research_target["venue_id"] = identity["venue_id"]
            research_target["venue_slug"] = identity["venue_slug"]
            research["target_match"] = research_target
            # Re-run the exact-ground gate using the independently established
            # identity. Finalized scorecards are served from the validated cache.
            try:
                collected = collect_from_discovered_urls(
                    urls, venue_id=identity["venue_id"], venue_slug=identity["venue_slug"],
                    target_date=str(target.get("date") or ""), cache=cache,
                    fetcher=fetcher, gender=gender,
                )
                raw_records = collected.get("scorecard_records") or raw_records
            except Exception as exc:
                return {"status": "venue_identity_recollection_failure", "error": str(exc), "exit_code": 2}
    accepted = (_importable_records(raw_records, identity, str(target.get("date") or ""), gender)
                if identity else [])
    accepted_keys = {key for row in accepted if (key := _record_key(row))}
    accepted_missing_id = [row for row in accepted if _record_key(row) is None]
    imported_with_ids = [row for row in accepted if _record_key(row) is not None]
    imported_missing_ids = accepted_missing_id

    prior_raw = research.get("google_scorecard_records") or []
    prior_missing = research.get("google_scorecard_records_missing_identifiers") or []
    all_raw = _merge_by_match(prior_raw, imported_with_ids)
    all_missing = _append_unique_records(prior_missing, imported_missing_ids)
    existing_venue_rows = research.get("venue_last_10_matches") or []
    # Preserve primary-source scorecards after independent validation. Only
    # Google-attributed rows require the Google provenance revalidation below.
    primary_existing = _verified_primary_venue_rows(existing_venue_rows, target)
    canonical_existing = (_revalidate_existing_canonical(
        existing_venue_rows, prior_raw, identity, str(target.get("date") or ""), gender,
    ) if identity else [])
    new_venue_rows = ([
        row for row in (collected.get("records") or [])
        if isinstance(row, dict) and _record_key(row)
        and str(row.get("venue_id") or "") == identity["venue_id"]
        and str(row.get("venue_slug") or "") == identity["venue_slug"]
    ] if identity else [])
    merged_venue = _merge_venue_rows(primary_existing, canonical_existing, new_venue_rows)
    venue_rows = merged_venue[:10]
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
        "venue_identity_status": "verified" if identity else identity_error,
        "venue_collection_status": collected.get("status"),
        "imported_count": len(accepted),
        "accepted_missing_id_count": len(accepted_missing_id),
        "missing_venue_row_count": missing_venue_rows,
        "canonical_import_complete": bool(accepted) and missing_venue_rows == 0,
        "candidate_url_count": collected.get("candidate_url_count", len(urls)),
        "retrieved_scorecard_count": collected.get("retrieved_scorecard_count", len(raw_records)),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    research["venue_last_10_matches"] = venue_rows
    panel_import = _merge_google_panels(research, raw_records, target)
    same_ground_import = (_merge_google_same_ground(
        research, collected.get("qualifying_records") or collected.get("records") or [],
        target, identity,
    ) if identity else {
        "verified": False,
        "skipped_reason": identity_error,
    })
    research["google_panel_scorecard_import"] = {
        **panel_import,
        "same_ground": same_ground_import,
        "candidate_url_count": len(urls),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    if identity and collected.get("ground_stats") is not None and len(venue_rows) == 10:
        research["ground_stats"] = collected["ground_stats"]
    _atomic_write_json(research_path, research)
    status = research["google_scorecard_import"]["status"]
    # A missing/invalid venue ID blocks only venue-specific evidence. Google
    # H2H and both team-form panels have still been independently searched,
    # fetched and validated, so this is a successful partial collection run.
    result_status = "panels_only_venue_identity_missing" if identity_error else status
    return {**research["google_scorecard_import"], "status": result_status,
            "exit_code": 0 if identity_error or status == "ok" else 1}


def main() -> int:
    result = run_bridge()
    print(json.dumps(result, sort_keys=True))
    return int(result.get("exit_code", 2))


if __name__ == "__main__":
    raise SystemExit(main())

