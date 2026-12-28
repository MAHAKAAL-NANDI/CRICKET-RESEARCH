#!/usr/bin/env python3
"""Google discovery, canonical URL caching and strict cricket scorecard validation.

Search results are discovery hints only. Only retrieved, reconciled scorecards
can enter the verified scorecard tier. Aggregate venue tables are a separate type.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_KEYS = {"gclid", "fbclid", "dclid", "msclkid", "yclid"}
TRACKING_PREFIXES = ("utm_",)
APPROVED_SCORECARD_HOSTS = {
    "espncricinfo.com", "www.espncricinfo.com",
    "cricinfo.com", "www.cricinfo.com",
    "cricbuzz.com", "www.cricbuzz.com",
    "cricsheet.org", "www.cricsheet.org",
}
SCORECARD_PATH_HINTS = ("/full-scorecard", "/scorecard/", "/live-cricket-scorecard/")


def canonicalize_url(url: str) -> str:
    """Normalize a public URL before cache lookup; preserve meaningful query keys."""
    parsed = urlsplit(str(url or "").strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("only absolute HTTPS source URLs can be cached")
    host = parsed.hostname.lower().rstrip(".")
    port = parsed.port
    netloc = host if port in (None, 443) else f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parsed.path or "/").rstrip("/") or "/"
    query = [
        (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.casefold() not in TRACKING_KEYS
        and not key.casefold().startswith(TRACKING_PREFIXES)
    ]
    query.sort()
    return urlunsplit(("https", netloc, path, urlencode(query, doseq=True), ""))


def cache_key(url: str) -> str:
    return hashlib.sha256(canonicalize_url(url).encode("utf-8")).hexdigest()


class ScorecardCache:
    """SQLite page cache with explicit permanent-history or expiring-page policy."""

    PERMANENT_STATUSES = {"verified", "dls_verified", "excluded_no_result"}

    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS fetched_pages (
                cache_key TEXT PRIMARY KEY,
                canonical_url TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                http_status INTEGER NOT NULL,
                content_type TEXT NOT NULL,
                body TEXT NOT NULL,
                cache_tier TEXT NOT NULL DEFAULT 'legacy',
                match_status TEXT,
                expires_at TEXT
            )""")
            # Migrate databases created by the first foundation commit.
            columns = {row[1] for row in db.execute("PRAGMA table_info(fetched_pages)")}
            for name, declaration in (
                ("cache_tier", "TEXT NOT NULL DEFAULT 'legacy'"),
                ("match_status", "TEXT"),
                ("expires_at", "TEXT"),
            ):
                if name not in columns:
                    db.execute(f"ALTER TABLE fetched_pages ADD COLUMN {name} {declaration}")
            # Old rows have no proven match status or expiry policy; never trust them
            # as permanent historical records after this policy migration.
            db.execute("DELETE FROM fetched_pages WHERE cache_tier='legacy'")

    @contextmanager
    def _connect(self):
        """Open a short-lived SQLite connection and always close it."""
        db = sqlite3.connect(self.path)
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, url: str):
        key = cache_key(url)
        now = datetime.now(timezone.utc)
        with self._connect() as db:
            row = db.execute(
                "SELECT canonical_url, fetched_at, http_status, content_type, body, "
                "cache_tier, match_status, expires_at "
                "FROM fetched_pages WHERE cache_key=?", (key,)
            ).fetchone()
            if row and row[7]:
                expires_at = datetime.fromisoformat(row[7])
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if expires_at <= now:
                    db.execute("DELETE FROM fetched_pages WHERE cache_key=?", (key,))
                    return None
        if not row:
            return None
        return dict(zip(
            ("source_url", "fetched_at", "http_status", "content_type", "body",
             "cache_tier", "match_status", "expires_at"),
            row,
        ))

    def put(self, url: str, body: str, http_status: int = 200,
            content_type: str = "text/html", fetched_at: str | None = None,
            *, permanent: bool, match_status: str | None = None,
            ttl_seconds: int | None = None, cacheable: bool = True):
        """Cache finalized history permanently, transient pages only for a TTL.

        Callers must explicitly choose permanent=True or a positive ttl_seconds.
        Set cacheable=False to bypass storage for live/unparsed pages entirely.
        """
        if not cacheable:
            return None
        if permanent:
            if match_status not in self.PERMANENT_STATUSES:
                raise ValueError(
                    "permanent cache requires finalized status: verified, "
                    "dls_verified, or excluded_no_result"
                )
            if ttl_seconds is not None:
                raise ValueError("permanent cache entries must not specify ttl_seconds")
            cache_tier, expires_at = "completed_historical", None
        else:
            if ttl_seconds is None or int(ttl_seconds) <= 0:
                raise ValueError("non-permanent cache entries require positive ttl_seconds")
            cache_tier = "transient"
            expires_at = (
                datetime.now(timezone.utc) + timedelta(seconds=int(ttl_seconds))
            ).isoformat()

        canonical = canonicalize_url(url)
        stamp = fetched_at or datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute(
                """INSERT OR REPLACE INTO fetched_pages
                   (cache_key, canonical_url, fetched_at, http_status, content_type,
                    body, cache_tier, match_status, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
                 canonical, stamp, int(http_status), content_type, body,
                 cache_tier, match_status, expires_at),
            )
        return canonical


def discovery_queries(venue: str, year: int, player_names=(), team_a="", team_b=""):
    """Build narrowly targeted queries; snippets never become imported records."""
    queries = [
        f'site:espncricinfo.com "{venue}" "full scorecard" T20 {year}',
        f'site:cricbuzz.com "{venue}" "full scorecard" T20 {year}',
        f'site:cricsheet.org "{venue}" T20 scorecard {year}',
    ]
    for name in player_names:
        queries.extend([
            f'site:espncricinfo.com/cricketers "{name}" T20 batting bowling',
            f'site:cricbuzz.com/profiles "{name}" T20 batting bowling',
        ])
    if team_a and team_b:
        queries.append(
            f'site:cricbuzz.com "{team_a}" vs "{team_b}" T20 head to head'
        )
    return queries


def is_scorecard_candidate(url: str) -> bool:
    """Reject snippets/articles/live blogs; this only admits URLs for retrieval."""
    try:
        canonical = canonicalize_url(url)
    except ValueError:
        return False
    parsed = urlsplit(canonical)
    host = parsed.hostname or ""
    if host not in APPROVED_SCORECARD_HOSTS:
        return False
    path = parsed.path.casefold()
    if any(word in path for word in ("/live-blog", "/commentary", "/news/", "/articles/")):
        return False
    return any(hint in path for hint in SCORECARD_PATH_HINTS) or (
        host.endswith("espncricinfo.com") and "/series/" in path and "/match/" in path
    ) or host.endswith("cricsheet.org")


def _overs_to_balls(value):
    match = re.fullmatch(r"\s*(\d+)(?:\.(\d))?\s*", str(value or ""))
    if not match:
        raise ValueError("invalid overs notation")
    overs, balls = int(match.group(1)), int(match.group(2) or 0)
    if balls > 5:
        raise ValueError("overs notation has more than five balls in the partial over")
    return overs * 6 + balls


def validate_scorecard(scorecard: dict, source_url: str, fetched_at: str | None = None):
    """Return an explicit status and provenance; never promote malformed HTML."""
    stamp = fetched_at or datetime.now(timezone.utc).isoformat()
    base = {
        "record_type": "innings_scorecard",
        "source_tier": "retrieved_scorecard",
        "source_url": canonicalize_url(source_url),
        "fetched_at": stamp,
    }
    if not isinstance(scorecard, dict):
        return {**base, "validation_status": "rejected", "validation_reason": "parser_error: scorecard is not an object"}
    result = str(scorecard.get("result") or "").strip()
    if re.search(r"\b(no result|abandoned|match abandoned)\b", result, re.I):
        return {**base, "validation_status": "excluded_no_result", "validation_reason": "match has no completed result"}
    dls = bool(scorecard.get("dls_applied")) or bool(re.search(r"\b(DLS|Duckworth.?Lewis|revised target)\b", result, re.I))
    innings = scorecard.get("innings")
    if not isinstance(innings, list) or len(innings) != 2:
        return {**base, "validation_status": "rejected", "validation_reason": "parse_error: exactly two innings objects required"}
    try:
        for index, inn in enumerate(innings, 1):
            total = int(inn["total_runs"])
            extras = inn["extras"]
            batter_runs = sum(int(item["runs"]) for item in inn["batters"])
            extras_total = sum(int(value) for value in extras.values())
            if batter_runs + extras_total != total:
                raise ValueError(f"innings {index}: batter runs plus extras do not equal innings total")
            legal_balls = int(inn["legal_balls"])
            if legal_balls <= 0:
                raise ValueError(f"innings {index}: legal-ball count is missing or invalid")
            bowler_balls = sum(_overs_to_balls(item["overs"]) for item in inn["bowlers"])
            if bowler_balls != legal_balls:
                raise ValueError(f"innings {index}: bowler overs do not reconcile to legal balls")
            bowler_conceded = sum(int(item["runs_conceded"]) for item in inn["bowlers"])
            byes = int(extras.get("byes", 0))
            legbyes = int(extras.get("legbyes", 0))
            penalty = int(extras.get("penalty", 0))
            if bowler_conceded != total - byes - legbyes - penalty:
                raise ValueError(f"innings {index}: bowler conceded runs do not reconcile")
        if not result:
            raise ValueError("confirmed match result is missing")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return {**base, "validation_status": "rejected", "validation_reason": str(exc)}
    status = "dls_verified" if dls else "verified"
    return {
        **base, "validation_status": status, "validation_reason": "",
        "match_id": str(scorecard.get("match_id") or ""),
        "format": str(scorecard.get("format") or ""),
        "gender": str(scorecard.get("gender") or ""),
        "result": result,
    }


SECTION_GATES = ("venue_scorecards", "player_histories", "h2h", "team_form")


def section_gates(section_status: dict):
    """Each section is independently closed unless explicitly complete and verified."""
    return {
        name: bool(
            isinstance(section_status.get(name), dict)
            and section_status[name].get("complete") is True
            and section_status[name].get("validation_status") == "verified"
        )
        for name in SECTION_GATES
    }


def telegram_delivery_allowed(section_status: dict) -> bool:
    """Fail closed: no Telegram send while any required research section is open."""
    return all(section_gates(section_status).values())
