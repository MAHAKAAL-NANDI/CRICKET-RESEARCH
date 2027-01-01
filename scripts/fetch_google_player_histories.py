#!/usr/bin/env python3
"""Use Google to discover Cricbuzz scorecards and ESPNcricinfo player histories.

Google results are discovery hints only. Cricbuzz match IDs are resolved to
completed scorecard JSON and exact player rows; ESPN profile pages are fetched
and their visible identities checked. Search snippets never become evidence.
"""
import json
import hashlib
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from html import escape
from pathlib import Path

# Direct script execution places scripts/ on sys.path; add the repository root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.history_provenance import (
    canonicalize_history_record,
    is_complete_history_provenance,
    is_unverified_espn_profile_summary,
)
from scripts.espn_profile_registry import identity_name_matches

from scripts.fetch_espn_player_histories import (
    DATA, FORMAT_ALIASES, PROFILE_IDS, fetch, norm, rows_from_html, to_record,
)

GOOGLE_LABEL = "Google-discovered Cricbuzz, Cricmetric and ESPN player scorecards"
GOOGLE_URL = "https://www.google.com/search?"
_DDG_BREAKER = {"open": False, "reason": ""}
PROFILE_RE = re.compile(r"^/cricketers/([a-z0-9-]+)-(\d+)/?$", re.I)

# Verified current-squad fallback candidates. Google discovery still runs first;
# each ID is only a candidate: live Cricbuzz scorecard JSON must independently
# verify exact player ID, men's T20 format, completed result, date and scorecard rows.
KNOWN_SCORECARD_MATCHES = {
    "calvinharrison": {
        # Exact target date prevents these reviewed IDs being reused as a stale
        # career snapshot for a later fixture.
        "target_date": "2026-12-30",
        "player_id": "18415",
        "match_ids": [
            "176470", "176481", "176485",  # England Lions v West Indies A T20s
            "159210", "159357", "159038", "159133", "159199", "159243",  # T20 Blast 2026
        ],
    },
    "williambosisto": {
        # Fixture-scoped candidates individually checked against Cricbuzz
        # scorecard JSON: exact player ID, completed men's T20, non-DLS result.
        "target_date": "2026-12-30",
        "player_id": "8487",
        "match_ids": [
            "177743", "138128", "138006", "137921",
            "109973", "109965", "109941", "109929", "109893", "109813",
        ],
    },
    "matthewgilkes": {
        # Fixture-scoped candidates individually checked against Cricbuzz
        # scorecard JSON: exact player ID, completed men's T20, non-DLS result.
        "target_date": "2026-12-30",
        "player_id": "14495",
        "match_ids": [
            "123287", "123210", "123144", "123127", "123089",
            "50524", "50361", "37081", "37007", "36987",
        ],
    },
}


def merge_known_scorecard_candidates(player_name, discovered, target_date=None):
    """Place current-fixture fallback IDs first, then append unique Google discoveries."""
    result = []
    seen = set()
    player_key = norm(player_name)
    # The published squad uses "Matt Gilkes", while the verified Cricbuzz
    # profile is titled "Matthew Gilkes". Resolve this exact alias before
    # selecting the fixture-scoped scorecard candidates.
    if player_key == "mattgilkes":
        player_key = "matthewgilkes"
    known = KNOWN_SCORECARD_MATCHES.get(player_key, {})
    match_ids = known.get("match_ids", []) if target_date == known.get("target_date") else []
    for match_id in match_ids:
        if match_id not in seen:
            result.append({"match_id": match_id, "player_id": known["player_id"]})
            seen.add(match_id)
    for candidate in discovered or []:
        match_id = str(candidate.get("match_id") or "").strip()
        if match_id and match_id not in seen:
            result.append({**candidate, "match_id": match_id})
            seen.add(match_id)
    return result


class GooglePlayerProfileParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current = None
        self.profiles = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        parsed = urllib.parse.urlsplit(href)
        if parsed.path.startswith("/url"):
            params = urllib.parse.parse_qs(parsed.query)
            href = (params.get("q") or params.get("url") or [""])[0]
            parsed = urllib.parse.urlsplit(href)
        host = (parsed.hostname or "").casefold()
        match = PROFILE_RE.match(parsed.path)
        if parsed.scheme == "https" and host in {"espncricinfo.com", "www.espncricinfo.com"} and match:
            self.current = {"url": urllib.parse.urlunsplit(("https", "www.espncricinfo.com", parsed.path.rstrip("/"), "", "")),
                            "slug": match.group(1), "player_id": match.group(2), "text": []}

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.current["label"] = " ".join(" ".join(self.current.pop("text")).split())
            self.profiles.append(self.current)
            self.current = None


class ProfileIdentityParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.identity_text = []
        self.heading_text = []
        self.in_title = False
        self.in_heading = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "meta" and attrs.get("property") in {"og:title", "twitter:title"}:
            self.identity_text.append(attrs.get("content") or "")
        if tag == "h1":
            self.in_title = True
            self.in_heading = True

    def handle_data(self, data):
        if self.in_title and data.strip():
            self.identity_text.append(data.strip())
            if self.in_heading:
                self.heading_text.append(data.strip())

    def handle_endtag(self, tag):
        if tag in {"title", "h1"}:
            self.in_title = False
        if tag == "h1":
            self.in_heading = False


class DuckDuckGoResultParser(HTMLParser):
    """Unwrap DDG redirect links into direct URLs for strict source-specific parsing."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        parsed = urllib.parse.urlsplit(href)
        params = urllib.parse.parse_qs(parsed.query)
        target = (params.get("uddg") or params.get("url") or params.get("q") or [""])[0]
        if target:
            href = urllib.parse.unquote(target)
            parsed = urllib.parse.urlsplit(href)
        if parsed.scheme == "https" and parsed.hostname:
            self.urls.append(urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, "")))


class DuckDuckGoChallengeError(RuntimeError):
    pass


def duckduckgo_search_links(query, searcher=None):
    """Run DDG only until its first explicit challenge/deferred response."""
    if _DDG_BREAKER["open"]:
        return []
    search = searcher or fetch
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    try:
        page = search(url)
    except urllib.error.HTTPError as exc:
        if exc.code == 202:
            _DDG_BREAKER.update({"open": True, "reason": "HTTP 202 challenge/deferred"})
            raise DuckDuckGoChallengeError(_DDG_BREAKER["reason"]) from None
        raise
    status = getattr(page, "status_code", getattr(page, "status", 200))
    if status == 202:
        _DDG_BREAKER.update({"open": True, "reason": "HTTP 202 challenge/deferred"})
        raise DuckDuckGoChallengeError(_DDG_BREAKER["reason"])
    body = getattr(page, "text", page)
    if isinstance(body, bytes):
        body = body.decode("utf-8", errors="replace")
    text_body = str(body or "")
    lowered = text_body.casefold()
    challenge_markers = (
        "anomaly-modal", "bot challenge", "automated requests", "captcha",
        "unusual traffic", "challenge-platform",
    )
    if any(marker in lowered for marker in challenge_markers):
        _DDG_BREAKER.update({"open": True, "reason": "HTTP 200 challenge HTML"})
        raise DuckDuckGoChallengeError(_DDG_BREAKER["reason"])
    parser = DuckDuckGoResultParser()
    parser.feed(text_body)
    return parser.urls


def duckduckgo_cricbuzz_candidates(player_name, target_date, player_id=None, searcher=None):
    name = str(player_name or "").strip()
    queries = (
        f'"{name}" site:cricbuzz.com/player-match-performance/match T20',
        f'"{name}" site:cricbuzz.com/live-cricket-scorecard T20 scorecard',
        f'"{name}" site:cricbuzz.com/cricket-match-facts T20 scorecard',
    )
    unique = {}
    for query in queries:
        try:
            urls = duckduckgo_search_links(query, searcher=searcher)
        except DuckDuckGoChallengeError as exc:
            print(f"DuckDuckGo breaker opened during Cricbuzz fallback: {exc}")
            break
        except Exception as exc:
            print(f"DuckDuckGo Cricbuzz fallback query failed for {name}: {exc}")
            continue
        # Existing parser applies Cricbuzz host and endpoint allowlists to URLs.
        parser = GoogleCricbuzzPerformanceParser()
        parser.feed("".join(f'<a href="{escape(url, quote=True)}">result</a>' for url in urls))
        for item in parser.matches:
            if player_id and item.get("player_id") and str(item["player_id"]) != str(player_id):
                continue
            unique[item["match_id"]] = item
        if len(unique) >= 15:
            break
    return list(unique.values())


def duckduckgo_espn_profile_candidates(player_name, searcher=None):
    name = str(player_name or "").strip()
    queries = (
        f'"{name}" site:espncricinfo.com/cricketers profile',
        f'"{name}" ESPNcricinfo cricketer T20',
    )
    unique = {}
    for query in queries:
        try:
            urls = duckduckgo_search_links(query, searcher=searcher)
        except DuckDuckGoChallengeError as exc:
            print(f"DuckDuckGo breaker opened during ESPN profile fallback: {exc}")
            break
        except Exception as exc:
            print(f"DuckDuckGo ESPN profile fallback query failed for {name}: {exc}")
            continue
        parser = GooglePlayerProfileParser()
        parser.feed("".join(f'<a href="{escape(url, quote=True)}">result</a>' for url in urls))
        for item in parser.profiles:
            unique[item["player_id"]] = item
    return list(unique.values())


class GoogleCricbuzzPerformanceParser(HTMLParser):
    """Extract Cricbuzz match IDs from performance pages and scorecard URLs.

    A discovered URL is only a candidate. The fetched scorecard payload is
    independently checked for exact player identity, format, gender, completion,
    date, and team participation before it can become evidence.
    """
    PERFORMANCE_RE = re.compile(
        r"^/player-match-performance/match/(\d+)/player/(\d+)/(?:batting|bowling)/?$",
        re.I,
    )
    # Google sometimes indexes Cricbuzz scorecards under older/alternate URL
    # families. These remain candidates only; scorecard JSON identity checks
    # below determine whether a URL actually belongs to the requested player.
    SCORECARD_RE = re.compile(
        r"^/(?:live-cricket-scorecard|live-cricket-score|live-cricket-scores|"
        r"cricket-match-facts|cricket-match|match/scorecard)/(\d+)(?:/[^/]*)*/?$",
        re.I,
    )
    GOOGLE_HOSTS = {"", "google.com", "www.google.com"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.matches = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        parsed = urllib.parse.urlsplit(href)
        host = (parsed.hostname or "").casefold()
        if parsed.path == "/url" and host in self.GOOGLE_HOSTS:
            params = urllib.parse.parse_qs(parsed.query)
            href = (params.get("q") or params.get("url") or [""])[0]
            parsed = urllib.parse.urlsplit(urllib.parse.unquote(href))
            host = (parsed.hostname or "").casefold()
        if parsed.scheme != "https" or host not in {
            "cricbuzz.com", "www.cricbuzz.com", "m.cricbuzz.com"
        }:
            return
        performance = self.PERFORMANCE_RE.match(parsed.path)
        scorecard = self.SCORECARD_RE.match(parsed.path)
        if performance:
            item = {
                "match_id": performance.group(1),
                "player_id": performance.group(2),
                "url": urllib.parse.urlunsplit(("https", "www.cricbuzz.com", parsed.path.rstrip("/"), "", "")),
            }
        elif scorecard:
            item = {
                "match_id": scorecard.group(1),
                "player_id": None,
                "url": urllib.parse.urlunsplit(("https", "www.cricbuzz.com", parsed.path.rstrip("/"), "", "")),
            }
        else:
            return
        if not any(existing["match_id"] == item["match_id"] for existing in self.matches):
            self.matches.append(item)


class GoogleCricmetricMatchParser(HTMLParser):
    """Extract Cricmetric match-scorecard URLs from Google result links."""
    MATCH_RE = re.compile(r"^/match/([a-z0-9_]+)/?$", re.I)

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.matches = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        parsed = urllib.parse.urlsplit(href)
        host = (parsed.hostname or "").casefold()
        if parsed.path == "/url" and host in {"", "google.com", "www.google.com"}:
            params = urllib.parse.parse_qs(parsed.query)
            href = urllib.parse.unquote((params.get("q") or params.get("url") or [""])[0])
            parsed = urllib.parse.urlsplit(href)
            host = (parsed.hostname or "").casefold()
        match = self.MATCH_RE.match(parsed.path)
        if parsed.scheme == "https" and host in {"cricmetric.com", "www.cricmetric.com"} and match:
            match_id = match.group(1)
            if match_id not in self.matches:
                self.matches.append(match_id)


class CricmetricScorecardParser(HTMLParser):
    """Parse full Cricmetric innings tables, not search snippets or career summaries."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.page_text = []
        self.in_panel = False
        self.panel_text = []
        self.panel_links = []
        self.header_text = ""
        self.header_links = []
        self.innings_team = ""
        self.in_table = False
        self.table_rows = []
        self.row = None
        self.cell_text = None
        self.cell_anchor = ""
        self.in_anchor = False
        self.anchor_href = ""
        self.anchor_text = []
        self.tables = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(str(attrs.get("class") or "").split())
        if tag == "div" and "panel-heading" in classes:
            self.in_panel = True
            self.panel_text = []
            self.panel_links = []
        elif tag == "table":
            self.in_table = True
            self.table_rows = []
        elif tag == "tr" and self.in_table:
            self.row = []
        elif tag in {"td", "th"} and self.in_table:
            self.cell_text = []
            self.cell_anchor = ""
        elif tag == "a":
            self.in_anchor = True
            self.anchor_href = str(attrs.get("href") or "")
            self.anchor_text = []

    def handle_data(self, data):
        value = str(data or "")
        if not value:
            return
        self.page_text.append(value)
        if self.in_panel:
            self.panel_text.append(value)
        if self.cell_text is not None:
            self.cell_text.append(value)
        if self.in_anchor:
            self.anchor_text.append(value)

    def handle_endtag(self, tag):
        if tag == "a" and self.in_anchor:
            label = " ".join(" ".join(self.anchor_text).split())
            if self.in_panel and label:
                self.panel_links.append((self.anchor_href, label))
            if self.cell_text is not None and label:
                self.cell_anchor = label
            self.in_anchor = False
            self.anchor_href = ""
            self.anchor_text = []
        elif tag in {"td", "th"} and self.cell_text is not None:
            if self.row is not None:
                self.row.append({
                    "text": " ".join(" ".join(self.cell_text).split()),
                    "anchor": self.cell_anchor,
                })
            self.cell_text = None
            self.cell_anchor = ""
        elif tag == "tr" and self.in_table and self.row is not None:
            self.table_rows.append(self.row)
            self.row = None
        elif tag == "table" and self.in_table:
            if self.table_rows:
                headers = [norm(cell.get("text")) for cell in self.table_rows[0]]
                kind = headers[0] if headers else ""
                if kind in {"batter", "bowler"}:
                    self.tables.append({
                        "kind": kind,
                        "innings_team": self.innings_team,
                        "rows": self.table_rows[1:],
                    })
            self.in_table = False
            self.table_rows = []
        elif tag == "div" and self.in_panel:
            heading = " ".join(" ".join(self.panel_text).split())
            if re.search(r"\bInning\s*:", heading, re.I):
                self.innings_team = re.split(r"\bInning\s*:", heading, maxsplit=1, flags=re.I)[0].strip()
            elif not self.header_text:
                self.header_text = heading
                self.header_links = list(self.panel_links)
            self.in_panel = False
            self.panel_text = []
            self.panel_links = []


CRICMETRIC_PLAYER_ALIASES = {
    "michaelarcher": {"aliases": {"mwarcher", "michaelarcher"}, "search_terms": ["Michael Archer", "MW Archer"], "teams": {"melbournerenegadesacademy", "victoriacaxi"}},
    "matthennig": {"aliases": {"mhennig", "matthennig", "matthewhennig"}, "search_terms": ["Matt Hennig", "Matthew Hennig", "M Hennig"], "teams": {"melbournerenegades"}},
    "brycejackson": {"aliases": {"bajackson", "brycejackson"}, "search_terms": ["Bryce Jackson", "BA Jackson"], "teams": {"perthscorchersacademy"}},
}

# These scorecard IDs were discovered and checked against the exact player row
# for the 1 January 2027 Melbourne Renegades v Sydney Sixers fixture. They are
# date-scoped candidates only; every page is fetched and parsed again at runtime.
KNOWN_CRICMETRIC_MATCHES = {
    "michaelarcher": {"target_date": "2027-01-01", "match_ids": [
        "tet2025_06", "tet2025_15", "tet2025_22", "tet2025_24", "tet2025_28",
    ]},
    "matthennig": {"target_date": "2027-01-01", "match_ids": [
        "tet2024_05", "tet2024_12", "tet2024_15", "tet2024_17", "tet2024_21",
    ]},
    "brycejackson": {"target_date": "2027-01-01", "match_ids": [
        "tet2025_08", "tet2025_12", "tet2025_21", "tet2025_29", "tet2025_34",
    ]},
}


def google_cricmetric_match_candidates(player_name, searcher=None):
    key = norm(player_name)
    config = CRICMETRIC_PLAYER_ALIASES.get(key)
    if not config:
        return []
    search = searcher or fetch
    search_terms = list(config.get("search_terms") or [str(player_name or "")])
    # Search readable full names and exact scorecard abbreviations; snippets
    # remain discovery-only and never become report evidence.
    queries = [
        f'site:cricmetric.com/match/ "{term}" T20'
        for term in search_terms if str(term).strip()
    ]
    unique = []
    failures = []
    for query in queries:
        url = GOOGLE_URL + urllib.parse.urlencode({"q": query, "num": "20"})
        try:
            page = search(url)
            body = validate_google_search_page(page, "Google Cricmetric discovery")
            parser = GoogleCricmetricMatchParser()
            parser.feed(body)
            for match_id in parser.matches:
                if match_id not in unique:
                    unique.append(match_id)
        except Exception as exc:
            failures.append(str(exc))
    return unique, failures


def parse_cricmetric_scorecard(body, player_name, target_date, target_gender, match_id):
    """Return a player record only when the fetched full scorecard proves the row."""
    key = norm(player_name)
    config = CRICMETRIC_PLAYER_ALIASES.get(key)
    if not config:
        return None
    raw = body if isinstance(body, bytes) else str(body or "").encode("utf-8")
    html = raw.decode("utf-8", "replace")
    parser = CricmetricScorecardParser()
    parser.feed(html)
    header = parser.header_text
    if not header:
        return None
    date_match = re.search(r"\b([A-Z][a-z]{2}\s+\d{1,2},\s+\d{4})\b", header)
    if not date_match:
        return None
    try:
        match_date = datetime.strptime(date_match.group(1), "%b %d, %Y").date().isoformat()
        if match_date >= str(target_date):
            return None
    except ValueError:
        return None
    teams = [label for href, label in parser.header_links if "team.py" in href]
    venue_link = next(((href, label) for href, label in parser.header_links if "venue.py" in href), None)
    if len(teams) != 2 or not venue_link:
        return None
    venue_query = urllib.parse.parse_qs(urllib.parse.urlsplit(venue_link[0]).query)
    match_format = " ".join(venue_query.get("format", [])).upper()
    category = " ".join(venue_query.get("category", [])).casefold()
    if "T20" not in match_format or category not in {"men", "male", "mens"}:
        return None
    page_text = " ".join(parser.page_text).casefold()
    if any(term in page_text for term in ("no result", "abandoned", "cancelled", "cancelled match", "dls")):
        return None
    if not re.search(r"\bwon\s+(?:the\s+match|by)\b", page_text):
        return None

    aliases = config["aliases"]
    allowed_teams = config["teams"]
    batting = None
    bowling = None
    player_team = ""
    player_label = ""
    for table in parser.tables:
        innings_team = table.get("innings_team") or ""
        if norm(innings_team) not in {norm(team) for team in teams}:
            continue
        for row in table.get("rows") or []:
            cells = row.get("cells") if isinstance(row, dict) else row
            if not cells or not isinstance(cells, list):
                continue
            label = str(cells[0].get("anchor") or cells[0].get("text") or "").strip()
            if norm(label) not in aliases:
                continue
            player_label = label
            if table["kind"] == "batter":
                player_team = innings_team
                def number(index):
                    try:
                        value = str(cells[index].get("text") or "").replace(",", "").strip()
                        return float(value) if value not in {"", "-"} else None
                    except (IndexError, TypeError, ValueError):
                        return None
                runs, balls = number(1), number(2)
                if runs is None or balls is None:
                    return None
                batting = {
                    "runs": int(runs), "balls": int(balls),
                    "strike_rate": number(3), "fours": int(number(4) or 0),
                    "sixes": int(number(5) or 0),
                    "dismissal": str(cells[0].get("text") or "").strip(),
                }
            else:
                other = next((team for team in teams if norm(team) != norm(innings_team)), "")
                player_team = other
                def bowling_number(index):
                    try:
                        value = str(cells[index].get("text") or "").replace(",", "").strip()
                        return float(value) if value not in {"", "-"} else None
                    except (IndexError, TypeError, ValueError):
                        return None
                overs, conceded, wickets = bowling_number(1), bowling_number(2), bowling_number(3)
                if overs is None or conceded is None or wickets is None:
                    return None
                bowling = {
                    "overs": str(cells[1].get("text") or "").strip(),
                    "runs": int(conceded), "wickets": int(wickets),
                    "economy": bowling_number(4),
                }
    if not player_team or norm(player_team) not in allowed_teams:
        return None
    opponent = next((team for team in teams if norm(team) != norm(player_team)), "")
    if not opponent or not player_label:
        return None
    source = "https://cricmetric.com/match/" + str(match_id)
    if not batting and not bowling:
        return None
    return {
        "date": match_date, "match_date": match_date, "opponent": opponent,
        "competition": ("Top End T20 Series 2025" if str(match_id).startswith("tet2025_")
                        else "Top End T20 Series 2024" if str(match_id).startswith("tet2024_")
                        else "Big Bash League 2026-27" if str(match_id).startswith("bbl2026_")
                        else "Men's T20"),
        "venue": venue_link[1], "format": "T20", "gender": "male",
        "source": source, "source_url": source, "sources": [source],
        "source_name": "Cricmetric scorecard", "match_id": "cricmetric_" + str(match_id),
        "player_name_on_scorecard": player_label,
        "batting": batting or {"status": "did_not_bat"},
        "bowling": bowling or {"status": "did_not_bowl"},
        "content_sha256": hashlib.sha256(raw).hexdigest(),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def collect_google_cricmetric_scorecards(player, target_date, *, target_gender="male", searcher=None, fetcher=None):
    name = str(player.get("name") or "").strip()
    key = norm(name)
    config = CRICMETRIC_PLAYER_ALIASES.get(key)
    if not name or not config or str(target_gender or "").casefold() != "male":
        return 0
    discovered, search_errors = google_cricmetric_match_candidates(name, searcher=searcher)
    known = KNOWN_CRICMETRIC_MATCHES.get(key, {})
    candidates = []
    if str(target_date) == known.get("target_date"):
        candidates.extend(known.get("match_ids") or [])
    for match_id in discovered:
        if match_id not in candidates:
            candidates.append(match_id)
    fetch = fetcher or globals()["fetch"]
    fresh = []
    errors = list(search_errors)
    for match_id in candidates:
        url = "https://cricmetric.com/match/" + str(match_id)
        try:
            body = fetch(url)
            record = parse_cricmetric_scorecard(body, name, target_date, target_gender, match_id)
            if record:
                fresh.append(record)
        except Exception as exc:
            errors.append(str(match_id) + ": " + str(exc)[:160])
    if not fresh:
        if errors:
            raise RuntimeError("Cricmetric scorecard recovery failed: " + " | ".join(errors[:3]))
        return 0
    player["recent_matches"] = merge_history_records(
        player.get("recent_matches") or [], fresh,
        verified_at=player.get("history_checked_at") or datetime.now(timezone.utc).isoformat(),
    )
    count = verified_t20_history_count(player["recent_matches"], target_date, target_gender)
    player["history_required_records"] = 10
    player["history_verified_records"] = count
    if count >= 10:
        player["history_status"] = "complete_last_10"
    elif player.get("history_status") != "complete_career_under_10":
        player["history_status"] = "partial_verified_history"
    player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    checked = list(player.get("history_sources_checked") or [])
    if "Cricmetric scorecards" not in checked:
        checked.append("Cricmetric scorecards")
    player["history_sources_checked"] = checked
    player["history_coverage_note"] = f"{count}/10 verified T20-family scorecards after Cricmetric scorecard recovery."
    print(f"Cricmetric scorecard recovery for {name}: {len(fresh)} verified scorecards; retained {count}/10.")
    return len(fresh)


def google_cricbuzz_match_candidates(player_name, target_date, player_id=None, searcher=None):
    """Search Cricbuzz player-performance pages one query at a time, newest years first."""
    name = str(player_name or "").strip()
    if not name:
        return []
    try:
        target_year = int(str(target_date)[:4])
    except (TypeError, ValueError):
        target_year = datetime.now(timezone.utc).year
    queries = [
        f'site:cricbuzz.com/player-match-performance/match/ "{name}" "Big Bash League"',
        f'site:cricbuzz.com/player-match-performance/match/ "{name}" "T20 Blast"',
        f'site:cricbuzz.com/player-match-performance/match/ "{name}" "T20 Max"',
        f'site:cricbuzz.com/player-match-performance/match/ "{name}" T20',
        # Broader scorecard pages are useful when Google does not index the
        # player-performance endpoint. The scorecard API still verifies identity.
        f'site:cricbuzz.com/live-cricket-scorecard/ "{name}" T20',
        f'site:cricbuzz.com/live-cricket-scorecard/ "{name}" "Big Bash League"',
        f'site:cricbuzz.com/live-cricket-score/ "{name}" T20',
        # Google indexes Cricbuzz scorecards under multiple URL families. Search
        # match-facts and live-score pages too; all candidate IDs are still
        # accepted only after the scorecard API verifies exact player identity.
        f'site:cricbuzz.com/cricket-match-facts/ "{name}" T20 scorecard',
        f'site:cricbuzz.com/live-cricket-scores/ "{name}" T20 scorecard',
        f'site:cricbuzz.com "{name}" "T20 scorecard" match',
        # Alternate index phrasing used by Cricbuzz's older scorecard pages.
        f'site:cricbuzz.com "{name}" "match scorecard" T20',
        f'site:cricbuzz.com "{name}" "batting" "bowling" "Big Bash League"',
        f'site:cricbuzz.com "{name}" "scorecard" "T20 Blast"',
        f'site:cricbuzz.com/cricket-match/ "{name}" T20 scorecard',
        f'site:cricbuzz.com/match/scorecard/ "{name}" T20',
    ]
    if player_id:
        queries.append(
            f'site:cricbuzz.com/player-match-performance/match/ "{name}" "{player_id}" T20'
        )
        queries.append(
            f'site:cricbuzz.com/live-cricket-scorecard/ "{name}" "{player_id}" T20'
        )
    for year in range(target_year, max(target_year - 3, 2000) - 1, -1):
        queries.append(
            f'site:cricbuzz.com/player-match-performance/match/ "{name}" T20 {year}'
        )
        queries.append(
            f'site:cricbuzz.com/live-cricket-scorecard/ "{name}" T20 {year}'
        )

    search = searcher or fetch
    unique = {}
    failures = []
    for query in queries:
        url = GOOGLE_URL + urllib.parse.urlencode({"q": query, "num": "30"})
        try:
            page = search(url)
        except Exception as exc:
            classified = classify_google_search_error(exc, "Google Cricbuzz scorecard discovery")
            failures.append(f"{query}: {classified or exc}")
            continue
            continue
        body = validate_google_search_page(page, "Google Cricbuzz scorecard discovery")
        parser = GoogleCricbuzzPerformanceParser()
        parser.feed(body)
        print(f"Google Cricbuzz search for {name!r}: {len(parser.matches)} performance links from query {query!r}.")
        for item in parser.matches:
            # Performance-page links carry a Cricbuzz player ID and can be
            # prefiltered. Generic scorecard links have no player ID in the URL;
            # keep them because the fetched scorecard payload verifies the exact
            # player name/ID and team participation downstream.
            if player_id and item["player_id"] is not None and item["player_id"] != str(player_id):
                continue
            unique[item["match_id"]] = item
        # Ten candidates are enough to begin verification; expand only if fewer
        # were found, so Google does not repeatedly search an already complete player.
        if len(unique) >= 15:
            break
    if not unique:
        fallback = duckduckgo_cricbuzz_candidates(name, target_date, player_id, searcher=search)
        for item in fallback:
            unique[item["match_id"]] = item
    if not unique:
        details = " | ".join(failures) if failures else "Google returned no parseable Cricbuzz performance links across all query variants."
        raise RuntimeError("Google/DuckDuckGo Cricbuzz match-history discovery produced no usable candidates: " + details)
    return list(unique.values())


def fetch_cricbuzz_scorecard_json(match_id, fetcher=None):
    url = f"https://www.cricbuzz.com/api/mcenter/scorecard/{int(match_id)}"
    if fetcher is not None:
        raw = fetcher(url)
    else:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
                "Accept": "application/json,text/plain,*/*",
                "Referer": "https://www.cricbuzz.com/",
            },
        )
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read().decode("utf-8", "replace")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    return str(raw), json.loads(raw)


def cricbuzz_scorecard_record(payload, player_name, target_date, target_gender, match_id, player_id=None):
    """Build one sourced player-history row from a completed Cricbuzz scorecard."""
    header = payload.get("matchHeader") or {}
    raw_format = str(header.get("matchFormat") or "").strip().upper()
    format_aliases = {"T20": "T20", "T20I": "T20I", "IT20": "IT20"}
    record_format = format_aliases.get(raw_format)
    if not record_format:
        return None
    if int(header.get("matchId") or match_id) != int(match_id):
        return None
    if not (header.get("complete") is True or payload.get("matchComplete") is True
            or str(header.get("state") or "").casefold() == "complete"):
        return None

    result_text = " ".join(str(value or "") for value in (
        header.get("status"), header.get("result"), payload.get("status"),
        payload.get("matchResult"),
    )).casefold()
    if (not result_text
            or re.search(r"\bno result\b|\babandoned\b|\bcancelled\b|\bdls\b|duckworth|revised target|rain rule", result_text)
            or not re.search(r"\bwon by\b|\btied\b|\btie\b|\bdraw\b|\bsuper over\b", result_text)):
        return None

    team1 = str((header.get("team1") or {}).get("name") or "").strip()
    team2 = str((header.get("team2") or {}).get("name") or "").strip()
    series = str(header.get("seriesName") or header.get("seriesDesc") or "").strip()
    labels = " ".join((series, team1, team2, str(header.get("matchDescription") or ""))).casefold()
    womens = bool(re.search(r"\bwomen\b|\bwomens\b|\bwpl\b|\bwbb[l]?\b|\bfemale\b", labels))
    if target_gender == "male" and womens:
        return None
    if target_gender == "female" and not womens:
        return None
    if not team1 or not team2 or norm(team1) == norm(team2):
        return None

    timestamp = header.get("matchStartTimestamp")
    try:
        instant = datetime.fromtimestamp(int(timestamp) / 1000, timezone.utc)
    except (TypeError, ValueError, OSError):
        return None
    venue_data = header.get("venue") or {}
    offset = str(venue_data.get("timezone") or "+00:00")
    try:
        local_zone = datetime.strptime(offset, "%z").tzinfo
        match_date = instant.astimezone(local_zone).date().isoformat()
    except ValueError:
        match_date = instant.date().isoformat()
    if not match_date or match_date >= str(target_date):
        return None

    wanted = norm(player_name)
    expected_id = str(player_id or "")
    batting = {}
    bowling = {}
    player_teams = set()
    innings = payload.get("scoreCard") or []
    if not isinstance(innings, list) or not innings:
        return None

    def rows(value):
        if isinstance(value, dict):
            return list(value.values())
        if isinstance(value, list):
            return value
        return []

    for inn in innings:
        bat_details = inn.get("batTeamDetails") or {}
        bowl_details = inn.get("bowlTeamDetails") or {}
        bat_team = str(bat_details.get("batTeamName") or "").strip()
        bowl_team = str(bowl_details.get("bowlTeamName") or "").strip()
        for row in rows(bat_details.get("batsmenData")):
            row_name = str(row.get("batName") or row.get("batsmanName") or "").strip()
            row_id = str(row.get("batId") or row.get("batsmanId") or "")
            if (wanted and norm(row_name) == wanted) or (expected_id and row_id == expected_id):
                if not bat_team:
                    return None
                player_teams.add(bat_team)
                batting = {
                    "runs": int(row.get("runs") or 0),
                    "balls": int(row.get("balls") or 0),
                    "fours": int(row.get("fours") or 0),
                    "sixes": int(row.get("sixes") or 0),
                    "strike_rate": row.get("strikeRate"),
                    "dismissal": str(row.get("outDesc") or ""),
                }
        for row in rows(bowl_details.get("bowlersData")):
            row_name = str(row.get("bowlName") or row.get("bowlerName") or "").strip()
            row_id = str(row.get("bowlerId") or row.get("bowlId") or "")
            if (wanted and norm(row_name) == wanted) or (expected_id and row_id == expected_id):
                if not bowl_team:
                    return None
                player_teams.add(bowl_team)
                bowling = {
                    "overs": str(row.get("overs") if row.get("overs") is not None else ""),
                    "maidens": int(row.get("maidens") or 0),
                    "runs": int(row.get("runs") or 0),
                    "wickets": int(row.get("wickets") or 0),
                    "economy": row.get("economy"),
                }

    if len(player_teams) != 1:
        return None
    player_team = next(iter(player_teams))
    if norm(player_team) == norm(team1):
        opponent = team2
    elif norm(player_team) == norm(team2):
        opponent = team1
    else:
        return None
    if not batting:
        batting = {"status": "did_not_bat"}
    if not bowling:
        bowling = {"status": "did_not_bowl"}

    venue = str(venue_data.get("name") or "").strip()
    city = str(venue_data.get("city") or "").strip()
    if city and city.casefold() not in venue.casefold():
        venue = f"{venue}, {city}" if venue else city
    source_api = f"https://www.cricbuzz.com/api/mcenter/scorecard/{int(match_id)}"
    source_page = f"https://www.cricbuzz.com/live-cricket-scorecard/{int(match_id)}"
    return {
        "date": match_date,
        "opponent": opponent,
        "competition": series,
        "venue": venue,
        "format": record_format,
        "gender": target_gender,
        "source": source_api,
        "source_url": source_page,
        "sources": [source_api, source_page],
        "source_name": "Cricbuzz scorecard",
        "match_id": f"cricbuzz_scorecard:{int(match_id)}",
        "source_match_id": str(int(match_id)),
        "batting": batting,
        "bowling": bowling,
        "result": str(payload.get("status") or header.get("status") or ""),
    }


def canonical_t20_format(value):
    raw = str(value or "").strip().upper().replace("’", "'")
    raw = re.sub(r"^(?:MEN'?S?|WOMEN'?S?|MALE|FEMALE)\s+", "", raw)
    compact = re.sub(r"[^A-Z0-9]", "", raw)
    if compact.startswith("T20I"):
        return "T20I"
    if compact.startswith("IT20"):
        return "IT20"
    if compact.startswith("T20"):
        return "T20"
    return ""


def canonical_gender(value):
    normalized = re.sub(r"[^a-z]", "", str(value or "").casefold())
    if normalized in {"male", "men", "mens", "man", "m"}:
        return "male"
    if normalized in {"female", "women", "womens", "woman", "w", "f"}:
        return "female"
    return ""


def verified_t20_history_count(records, target_date, target_gender):
    """Count unique, sourced, pre-fixture T20-family rows that pass the history gate."""
    seen = set()
    for row in records or []:
        if not isinstance(row, dict):
            continue
        match_id = str(row.get("match_id") or "").strip()
        date = str(row.get("date") or "").strip()
        source = str(row.get("source_url") or row.get("source") or "").strip()
        if (not match_id or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)
                or date >= str(target_date) or not source.startswith("https://")):
            continue
        if canonical_t20_format(row.get("format")) not in {"T20", "T20I", "IT20"}:
            continue
        if canonical_gender(row.get("gender")) != target_gender:
            continue
        if not (isinstance(row.get("batting"), dict) and row.get("batting")
                and isinstance(row.get("bowling"), dict) and row.get("bowling")):
            continue
        host = (urllib.parse.urlsplit(source).hostname or "").casefold()
        if host.startswith("www."):
            host = host[4:]
        if host in {"espncricinfo.com", "cricinfo.com"} and not re.fullmatch(
            r"[0-9a-f]{64}", str(row.get("content_sha256") or "").casefold()
        ):
            continue
        seen.add(match_id)
    return len(seen)


def merge_history_records(existing, incoming, verified_at=None):
    """Merge only scorecard rows with complete, canonical provenance and figures."""
    merged = {}
    for source_row in list(existing or []) + list(incoming or []):
        row = canonicalize_history_record(source_row, verified_at)
        if not is_complete_history_provenance(row):
            continue
        if not str(row.get("opponent") or "").strip():
            continue
        if not isinstance(row.get("batting"), dict) or not row.get("batting"):
            continue
        if not isinstance(row.get("bowling"), dict) or not row.get("bowling"):
            continue
        date = str(row.get("match_date") or row.get("date") or "")
        opponent = norm(row.get("opponent"))
        record_format = str(row.get("format") or "").upper()
        key = (date, opponent, record_format)
        current = merged.get(key)
        if current is None:
            row["sources"] = list(row.get("sources") or [])
            if row.get("source_url") and row["source_url"] not in row["sources"]:
                row["sources"].append(row["source_url"])
            merged[key] = row
            continue
        for source in list(row.get("sources") or []) + [row.get("source_url") or row.get("source")]:
            if source and source not in current.setdefault("sources", []):
                current["sources"].append(source)
        incoming_id = str(row.get("match_id") or "")
        current_id = str(current.get("match_id") or "")
        if incoming_id.startswith(("cricbuzz_scorecard:", "espn_scorecard:", "ca_fixture:", "cricsheet:")) and not current_id.startswith(("cricbuzz_scorecard:", "espn_scorecard:", "ca_fixture:", "cricsheet:")):
            current["match_id"] = incoming_id
        for field in ("opponent", "competition", "venue", "format", "gender", "source", "source_url", "source_name", "source_match_id", "result", "content_sha256", "fetched_at", "match_date"):
            if not current.get(field) and row.get(field):
                current[field] = row[field]
        for field in ("batting", "bowling"):
            old_stats = dict(current.get(field) or {})
            new_stats = dict(row.get(field) or {})
            if old_stats.get("status") and new_stats and not new_stats.get("status"):
                old_stats = new_stats
            else:
                for stat, value in new_stats.items():
                    if value not in (None, "") and old_stats.get(stat) in (None, ""):
                        old_stats[stat] = value
            current[field] = old_stats
    return sorted(merged.values(), key=lambda row: str(row.get("match_date") or row.get("date") or ""), reverse=True)[:10]


def collect_google_cricbuzz_scorecards(player, target_date, *, target_gender="male", searcher=None, fetcher=None):
    name = str(player.get("name") or "").strip()
    if not name:
        return 0
    try:
        from scripts.fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS
        known = KNOWN_PROFILE_LINKS.get(norm(name))
        player_id = str(known[0]) if known else None
    except Exception:
        player_id = None
    discovery_error = None
    try:
        discovered = google_cricbuzz_match_candidates(name, target_date, player_id, searcher=searcher)
    except Exception as exc:
        discovery_error = exc
        discovered = []
        print(f"Google discovery unavailable for {name}; trying verified fallback IDs: {str(exc)[:180]}")
    candidates = merge_known_scorecard_candidates(name, discovered, target_date)
    print(f"Google Cricbuzz scorecard discovery for {name}: {len(discovered)} Google IDs + "
          f"{len(candidates) - len(discovered)} verified fallback IDs.")
    fresh = []
    errors = [f"Google discovery: {discovery_error}"] if discovery_error else []
    for candidate in candidates:
        match_id = candidate["match_id"]
        try:
            raw, payload = fetch_cricbuzz_scorecard_json(match_id, fetcher=fetcher)
            record = cricbuzz_scorecard_record(
                payload, name, target_date, target_gender, match_id,
                player_id=candidate.get("player_id") or player_id,
            )
            if not record:
                continue
            record["content_sha256"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            record["fetched_at"] = datetime.now(timezone.utc).isoformat()
            fresh.append(record)
        except Exception as exc:
            errors.append(f"{match_id}: {exc}")
        if len(fresh) >= 10:
            break
    if not fresh:
        if errors:
            raise RuntimeError("Google Cricbuzz scorecard retrieval failed: " + " | ".join(errors[:3]))
        print(f"Google Cricbuzz scorecard discovery for {name}: 0 verified T20 scorecards from {len(candidates)} candidates.")
        return 0
    print(f"Google Cricbuzz scorecard discovery for {name}: accepted {len(fresh)} scorecards; rejected {len(candidates) - len(fresh)} candidates.")

    checked_at = datetime.now(timezone.utc).isoformat()
    ordered = merge_history_records(
        player.get("recent_matches") or [], fresh,
        verified_at=player.get("history_checked_at") or checked_at,
    )
    player["recent_matches"] = ordered
    player["history_required_records"] = 10
    verified_count = verified_t20_history_count(ordered, target_date, target_gender)
    player["history_verified_records"] = verified_count
    if verified_count == 10:
        player["history_status"] = "complete_last_10"
    elif player.get("history_status") != "complete_career_under_10":
        player["history_status"] = "partial_verified_history"
    player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    checked = list(player.get("history_sources_checked") or [])
    if GOOGLE_LABEL not in checked:
        checked.append(GOOGLE_LABEL)
    player["history_sources_checked"] = checked
    player["history_coverage_note"] = f"{verified_count}/10 verified T20-family scorecards after Google Cricbuzz scorecard discovery."
    if discovery_error and verified_count < 10:
        raise RuntimeError(f"Google Cricbuzz discovery provider failure: {discovery_error}")
    return len(fresh)


GOOGLE_CHALLENGE_TERMS = (
    "unusual traffic", "recaptcha", "captcha", "consent.google.com",
    "before you continue to google", "our systems have detected",
    "automated queries", "sorry/index", "enable javascript to continue",
    "consent required", "traffic from your computer network",
)


def classify_google_search_error(exc, provider="Google"):
    """Return an explicit blocked/challenge reason, or None for a retryable error."""
    code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    message = str(exc).casefold()
    if code == 429 or "429" in message:
        return f"search_blocked_429: {provider} rate limited discovery."
    if code == 401 or "401" in message:
        return f"search_blocked_401: {provider} refused discovery (unauthorized)."
    if code == 403 or "403" in message:
        return f"search_blocked_403: {provider} refused discovery."
    if "consent" in message or "before you continue" in message:
        return f"search_challenge_consent: {provider} returned a consent/challenge page."
    if any(term in message for term in ("unusual traffic", "recaptcha", "captcha", "google.com/sorry")):
        return f"search_challenge: {provider} returned CAPTCHA or unusual-traffic markup."
    return None


def validate_google_search_page(page, provider="Google"):
    """Reject empty, rate-limited and challenge/interstitial bodies as failures."""
    status_code = getattr(page, "status_code", None)
    if status_code == 429:
        raise RuntimeError(f"search_blocked_429: {provider} rate limited this query.")
    if status_code == 401:
        raise RuntimeError(f"search_blocked_401: {provider} refused this query (unauthorized).")
    if status_code == 403:
        raise RuntimeError(f"search_blocked_403: {provider} refused this query.")
    body = getattr(page, "text", page)
    if isinstance(body, bytes):
        body = body.decode("utf-8", errors="replace")
    body = str(body or "")
    if not body.strip():
        raise RuntimeError(f"search_empty_body: {provider} returned an empty HTML body.")
    lowered = body.casefold()
    if any(term in lowered for term in GOOGLE_CHALLENGE_TERMS):
        status = "search_challenge_consent" if "consent" in lowered or "before you continue" in lowered else "search_challenge"
        raise RuntimeError(f"{status}: {provider} returned CAPTCHA, consent, or unusual-traffic markup.")
    if "www.google.com/sorry" in lowered or "google.com/sorry" in lowered:
        raise RuntimeError(f"search_challenge: {provider} unusual-traffic interstitial detected.")
    return body


def google_profile_candidates(player_name, searcher=None):
    name = str(player_name).strip()
    # Repeat Google discovery with distinct query formulations. Keep searching
    # after the first hit so ambiguous profiles are detected rather than silently
    # accepting whichever result happened to rank first.
    queries = (
        f'site:espncricinfo.com/cricketers/ "{name}" matches',
        f'site:espncricinfo.com/cricketers "{name}" T20 statistics',
        f'"{name}" ESPNcricinfo cricketer profile T20',
    )
    unique, failures = {}, []
    search = searcher or fetch
    for query in queries:
        url = GOOGLE_URL + urllib.parse.urlencode({"q": query, "num": "20"})
        try:
            page = search(url)
        except Exception as exc:
            classified = classify_google_search_error(exc, "Google player-profile discovery")
            failures.append(f"{query}: {classified or exc}")
            continue
            continue
        body = validate_google_search_page(page, "Google player-profile discovery")
        parser = GooglePlayerProfileParser()
        parser.feed(body)
        for item in parser.profiles:
            unique[item["player_id"]] = item
    if not unique:
        fallback = duckduckgo_espn_profile_candidates(name, searcher=search)
        for item in fallback:
            unique[item["player_id"]] = item
    if not unique:
        details = " | ".join(failures) if failures else "Google returned no parseable ESPNcricinfo profile links across all query variants."
        raise RuntimeError("Google/DuckDuckGo player-profile discovery produced no usable candidates: " + details)
    return list(unique.values())


def profile_identity_matches(identity, player_name):
    """Use the shared exact identity matcher for visible ESPN headings/titles."""
    if any(identity_name_matches(value, player_name) for value in identity.heading_text):
        return True
    return any(identity_name_matches(value, player_name) for value in identity.identity_text)


def resolve_google_profile(player_name, *, searcher=None, fetcher=None):
    fetcher = fetcher or fetch
    wanted = norm(player_name)
    registry_entry = PROFILE_IDS.get(wanted)
    try:
        candidates = google_profile_candidates(player_name, searcher=searcher)
    except RuntimeError as exc:
        # Preserve provider blocks: a registry fallback must not hide a Google
        # 401/403 or challenge response in the recovery ledger.
        if not registry_entry or any(token in str(exc).casefold() for token in (
            "search_blocked_401", "search_blocked_403", "search_challenge",
        )):
            raise
        player_id, slug = registry_entry
        candidates = [{
            "url": f"https://www.espncricinfo.com/cricketers/{slug}-{player_id}",
            "slug": slug,
            "player_id": str(player_id),
            "label": str(player_name),
            "registry_fallback": True,
        }]

    # A registered candidate must not be ignored merely because Google
    # returned unrelated or ambiguous candidates. Check the registered profile
    # directly; its visible title/name must still corroborate the requested player.
    attempted_profile_ids = set()
    if registry_entry:
        player_id, slug = registry_entry
        registered = {
            "url": f"https://www.espncricinfo.com/cricketers/{slug}-{player_id}",
            "slug": slug,
            "player_id": str(player_id),
            "label": str(player_name),
            "registry_fallback": True,
        }
        attempted_profile_ids.add(str(player_id))
        try:
            html = fetcher(registered["url"])
            identity = ProfileIdentityParser()
            identity.feed(str(html or ""))
            if profile_identity_matches(identity, player_name):
                return registered
        except Exception as exc:
            code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
            if code in (401, 403):
                raise RuntimeError(f"BLOCKED_PROVIDER: ESPNcricinfo profile HTTP {code}") from exc
            # Do not fetch the same profile again through a Google candidate.
            pass

    matches = []
    for candidate in candidates:
        if str(candidate.get("player_id") or "") in attempted_profile_ids:
            continue
        try:
            html = fetcher(candidate["url"])
        except Exception:
            continue
        identity = ProfileIdentityParser()
        identity.feed(str(html or ""))
        if profile_identity_matches(identity, player_name):
            matches.append(candidate)
    ids = {item["player_id"] for item in matches}
    if len(ids) != 1:
        raise RuntimeError("No uniquely name-matched ESPNcricinfo profile candidate for " + str(player_name))
    return matches[0]


def collect_player_history(player, target_date, *, target_gender="male", searcher=None, fetcher=None):
    """Collect ESPN profile-table summaries as diagnostics, never as scorecard evidence.

    The /matches profile table is an abbreviated summary and is not a full,
    independently verified scorecard. It must not be merged into recent_matches,
    used to update verified counts, or change history readiness.
    """
    name = str(player.get("name") or "").strip()
    if not name:
        return 0
    # Remove legacy ESPN profile-summary rows before network discovery, so a
    # failed provider request cannot leave old unverified rows in recent_matches.
    # Remove legacy ESPN profile-summary rows persisted by earlier collector
    # versions. ESPN-hosted records are currently ineligible without a byte-verifiable scorecard artifact.
    original_records = list(player.get("recent_matches") or [])
    retained = [
        existing for existing in original_records
        if not is_unverified_espn_profile_summary(existing)
    ]
    player["recent_matches"] = retained
    if len(retained) != len(original_records):
        verified_count = sum(
            1 for record in retained
            if is_complete_history_provenance(record)
            and str(record.get("opponent") or "").strip()
            and isinstance(record.get("batting"), dict) and bool(record.get("batting"))
            and isinstance(record.get("bowling"), dict) and bool(record.get("bowling"))
        )
        player["history_verified_records"] = verified_count
        # A prior check cannot certify the smaller post-purge history set.
        player.pop("history_checked_at", None)
        player["history_sources_checked"] = []
        if (
            player.get("history_status") == "complete_last_10" and verified_count < 10
        ) or player.get("history_status") in {
            "complete_career_under_10", "no_prior_appearances_confirmed",
        }:
            player["history_status"] = (
                "partial_verified_history" if verified_count
                else "no_verified_records_in_checked_sources"
            )
            player["history_coverage_note"] = (
                f"{verified_count}/10 independently sourced records remain after "
                "legacy ESPN rows were removed; coverage must be re-verified."
            )
            career = player.get("history_career_coverage")
            if isinstance(career, dict):
                career["coverage_complete"] = False
            player["history_sources_checked"] = []
    profile = resolve_google_profile(name, searcher=searcher, fetcher=fetcher)
    fetcher = fetcher or fetch
    matches_url = profile["url"].rstrip("/") + "/matches"
    rows = rows_from_html(fetcher(matches_url))
    diagnostics = []
    for row in rows:
        record = to_record(row, target_date, name, profile["player_id"], target_gender)
        if not record or record.get("format") not in {"T20", "T20I", "IT20"}:
            continue
        diagnostic = dict(record)
        # Remove fields that could make an abbreviated profile row look like
        # a full-scorecard evidence record if it is inspected or reused later.
        for field in (
            "match_id", "source", "source_url", "source_name", "fetched_at",
            "retrieved_at", "content_sha256",
        ):
            diagnostic.pop(field, None)
        diagnostic["profile_id"] = str(profile["player_id"])
        diagnostic["profile_url"] = profile["url"]
        diagnostic["identity_status"] = "name_match_only_unverified"
        diagnostic["verification_status"] = "unverified_profile_summary"
        diagnostic["diagnostic_source"] = "ESPNcricinfo profile match summary"
        diagnostic["diagnostic_reason"] = (
            "Abbreviated profile summary only; no independent identity corroboration "
            "or fetched and validated full scorecard."
        )
        diagnostics.append(diagnostic)

    existing = list(player.get("espn_profile_summary_diagnostics") or [])
    seen = {
        (str(item.get("date") or ""), str(item.get("opponent") or "").casefold())
        for item in existing if isinstance(item, dict)
    }
    for item in diagnostics:
        key = (str(item.get("date") or ""), str(item.get("opponent") or "").casefold())
        if key not in seen:
            existing.append(item)
            seen.add(key)
    player["espn_profile_summary_diagnostics"] = existing
    # Deliberately do not touch recent_matches, history_verified_records,
    # history_status, history_checked_at, or the coverage note here.
    if not diagnostics:
        raise RuntimeError("Google-discovered ESPN profile contained no T20-family rows for diagnostics.")
    return 0


def collection_failure_reason(final_count, source_errors, history_status=None):
    """Only fail this player when verified coverage is still incomplete.

    One source may fail (e.g. ESPN HTTP 403) while another source supplies the
    required ten verified scorecards. Source errors remain logged, but they must
    not override successful evidence coverage and block the report.
    """
    if int(final_count or 0) >= 10 or history_status == "complete_career_under_10":
        return None
    if source_errors:
        return " | ".join(str(error) for error in source_errors)
    return f"Only {int(final_count or 0)}/10 verified T20-family records after Cricbuzz, Cricmetric and ESPN Google searches."


def main(searcher=None, fetcher=None):
    _DDG_BREAKER.update({"open": False, "reason": ""})
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("Google player-history discovery skipped: invalid target date.", file=sys.stderr)
        return 0

    target_gender = str(target.get("gender") or "").casefold()
    if target_gender not in {"male", "female"}:
        labels = " ".join(str(target.get(k) or "") for k in ("team_1", "team_2", "competition")).casefold()
        target_gender = "female" if "women" in labels or "female" in labels else "male"
    updated, failures = 0, {}
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            records = player.get("recent_matches") or []
            coverage = player.get("history_career_coverage") or {}
            if (player.get("history_status") == "complete_career_under_10"
                    and coverage.get("coverage_complete") is True):
                continue
            if verified_t20_history_count(records, target_date, target_gender) >= 10:
                continue
            name = str(player.get("name") or "Unknown")
            source_errors = []
            cricbuzz_count = 0
            espn_count = 0
            try:
                cricbuzz_count = collect_google_cricbuzz_scorecards(
                    player, target_date, target_gender=target_gender,
                    searcher=searcher, fetcher=fetcher,
                )
            except Exception as exc:
                source_errors.append("Cricbuzz: " + str(exc))
            current_count = verified_t20_history_count(player.get("recent_matches") or [], target_date, target_gender)
            cricmetric_count = 0
            if current_count < 10:
                try:
                    cricmetric_count = collect_google_cricmetric_scorecards(
                        player, target_date, target_gender=target_gender,
                        searcher=searcher, fetcher=fetcher,
                    )
                except Exception as exc:
                    source_errors.append("Cricmetric: " + str(exc))
            current_count = verified_t20_history_count(player.get("recent_matches") or [], target_date, target_gender)
            if current_count < 10:
                try:
                    espn_count = collect_player_history(
                        player, target_date, target_gender=target_gender,
                        searcher=searcher, fetcher=fetcher,
                    )
                except Exception as exc:
                    source_errors.append("ESPNcricinfo: " + str(exc))
            count = cricbuzz_count + cricmetric_count + espn_count
            final_count = verified_t20_history_count(player.get("recent_matches") or [], target_date, target_gender)
            if count:
                updated += 1
                print(f"Google player history: {name} added {count} scorecards; retained {final_count}/10.")
            failure_reason = collection_failure_reason(
                final_count, source_errors, player.get("history_status")
            )
            if failure_reason:
                failures[name] = failure_reason
                print(f"Google player history unresolved for {name}: {failure_reason}", file=sys.stderr)
            elif source_errors:
                # Coverage passed with verified scorecards despite a degraded
                # source. Keep this diagnostic visible without failing readiness.
                print(
                    f"Google player history for {name} reached {final_count}/10; "
                    f"non-blocking source issues: {' | '.join(source_errors)}",
                    file=sys.stderr,
                )

    data["google_player_history_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["google_player_history_updated_count"] = updated
    data["google_player_history_failures"] = failures
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Google player-history discovery updated {updated} players; failures: {len(failures)}.")
    # A collector that leaves any player below ten verified appearances (and
    # without an independently audited shorter-career status) is not a
    # successful collection. Propagate this as a failed stage so the workflow
    # cannot print a misleading OK message for zero-evidence Google searches.
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("Google player-history discovery failed safely: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
