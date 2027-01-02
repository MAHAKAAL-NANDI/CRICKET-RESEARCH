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
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

# Direct script execution places scripts/ on sys.path; add the repository root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.history_provenance import canonicalize_history_record, is_complete_history_provenance
from scripts.history_verification import build_verification, evidence_priority, verified_records, verify_record
from scripts.validate_research_ready import validate_player_history_coverage

from scripts.fetch_espn_player_histories import (
    DATA, FORMAT_ALIASES, PROFILE_IDS, fetch, norm, rows_from_html, to_record,
)
from scripts.espncricinfo_scorecard_parser import parse_espncricinfo_scorecard

GOOGLE_LABEL = "Google-discovered Cricbuzz and ESPN player scorecards"
GOOGLE_URL = "https://www.google.co.in/search?gbv=1&"
PROFILE_RE = re.compile(r"^/cricketers/([a-z0-9-]+)-(\d+)/?$", re.I)


def google_search_fetch(url, fetcher=None, sleep=None, max_attempts=3):
    """Retry transient Google 429 responses a bounded number of times.

    A persistent block is raised after the bounded attempts so callers record
    the failure instead of hammering Google across every query.
    """
    fetcher = fetcher or fetch
    sleeper = sleep or time.sleep
    attempts = max(1, int(max_attempts))
    for attempt in range(attempts):
        try:
            return fetcher(url)
        except Exception as exc:
            code = getattr(exc, "code", None) or getattr(
                getattr(exc, "response", None), "status_code", None
            )
            if code != 429 or attempt + 1 >= attempts:
                raise
            headers = getattr(exc, "headers", None)
            retry_after = headers.get("Retry-After") if headers is not None else None
            try:
                delay = min(30, max(1, int(retry_after)))
            except (TypeError, ValueError):
                delay = min(8, 2 ** (attempt + 1))
            sleeper(delay)


# Verified current-squad fallback candidates. Google discovery still runs first;
# each ID is only a candidate: live Cricbuzz scorecard JSON must independently
# verify exact player ID, men's T20 format, completed result, date and scorecard rows.
KNOWN_SCORECARD_MATCHES = {
    # Fixture-scoped candidate IDs discovered from Cricbuzz match-performance
    # pages. Every ID is fetched from the scorecard API and independently
    # checked for exact player identity, completed men's T20-family result,
    # date before fixture, and retained response bytes before it can count.
    "calvinharrison": {
        "target_date": "2027-01-02",
        "player_id": "18415",
        "match_ids": [
            "176470", "176481", "176485",
            "159210", "159357", "159038", "159133", "159199", "159243",
            "111009", "111045",
            "167427", "167471", "167491", "167520", "167530", "167550",
        ],
    },
    "aneurindonald": {
        "target_date": "2027-01-02",
        "player_id": "10026",
        "match_ids": [
            "159060", "146004", "158456", "110801", "159188", "158396",
            "158983", "158587", "151352", "158533", "110789", "110345",
            "167427", "167471", "167491", "167520", "167530", "167550",
        ],
    },
    "hugoburdon": {
        "target_date": "2027-01-02",
        "player_id": "54210",
        "match_ids": ["167427", "167471", "167491", "167520", "167530", "167550"],
    },
    "aidanoconnor": {
        "target_date": "2027-01-02",
        "player_id": "54836",
        "match_ids": ["167427", "167471", "167491", "167520", "167530", "167550"],
    },
    "joelcurtis": {
        "target_date": "2027-01-02",
        "player_id": "52502",
        "match_ids": ["167427", "167471", "167491", "167520", "167530", "167550"],
    },
    "albertesterhuysen": {
        "target_date": "2027-01-02",
        "player_id": "1462973",
        "match_ids": ["167427", "167471", "167491", "167520", "167530", "167550"],
    },
    "willmalajczuk": {
        "target_date": "2027-01-02",
        "player_id": "1462907",
        "match_ids": ["167427", "167471", "167491", "167520", "167530", "167550"],
    },
    "williambosisto": {
        "target_date": "2027-01-02",
        "player_id": "8487",
        "match_ids": [
            "177743", "138128", "138006", "137921",
            "109973", "109965", "109941", "109929", "109893", "109813",
        ],
    },
    "matthewgilkes": {
        "target_date": "2027-01-02",
        "player_id": "14495",
        "match_ids": [
            "123287", "123210", "123144", "123127", "123089",
            "50524", "50361", "37081", "37007", "36987",
            "167427", "167471", "167491", "167520", "167530", "167550",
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


def normalize_google_result_href(href):
    """Unwrap Google redirects; keep direct HTTP targets rejected."""
    raw = str(href or "").replace("&amp;", "&").strip()
    parsed = urllib.parse.urlsplit(raw)
    host = (parsed.hostname or "").casefold()
    google_hosts = {"", "google.com", "www.google.com", "google.co.in", "www.google.co.in"}
    redirected = parsed.path.rstrip("/") == "/url" and host in google_hosts
    if redirected:
        params = urllib.parse.parse_qs(parsed.query)
        raw = (params.get("q") or params.get("url") or [""])[0]
        parsed = urllib.parse.urlsplit(urllib.parse.unquote(raw))
    if not parsed.scheme and parsed.netloc:
        parsed = urllib.parse.urlsplit("https:" + raw)
    if redirected and parsed.scheme == "http" and parsed.hostname:
        parsed = urllib.parse.urlsplit(
            urllib.parse.urlunsplit(("https", parsed.netloc, parsed.path, parsed.query, parsed.fragment))
        )
    return parsed


class GooglePlayerProfileParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current = None
        self.profiles = []
        self.raw_hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attributes = dict(attrs)
        href = attributes.get("href") or attributes.get("data-href") or attributes.get("data-url") or ""
        if href:
            self.raw_hrefs.append(href)
        parsed = normalize_google_result_href(href)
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
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "meta" and attrs.get("property") in {"og:title", "twitter:title"}:
            self.identity_text.append(attrs.get("content") or "")
        if tag == "h1":
            self.in_title = True

    def handle_data(self, data):
        if self.in_title and data.strip():
            self.identity_text.append(data.strip())

    def handle_endtag(self, tag):
        if tag in {"title", "h1"}:
            self.in_title = False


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
    SCORECARD_RE = re.compile(
        r"^/(?:live-cricket-scorecard|live-cricket-score|live-cricket-scores|cricket-match-facts)/(\d+)(?:/[^/]*)*/?$",
        re.I,
    )
    GOOGLE_HOSTS = {"", "google.com", "www.google.com"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.matches = []
        self.raw_hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attributes = dict(attrs)
        href = attributes.get("href") or attributes.get("data-href") or attributes.get("data-url") or ""
        if href:
            self.raw_hrefs.append(href)
        parsed = normalize_google_result_href(href)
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


def competition_search_terms(target_match=None, target_gender="male"):
    target_match = target_match or {}
    gender = str(target_gender or "").casefold()
    terms = [str(target_match.get("competition") or "").strip()]
    if gender == "female":
        terms.extend([
            "Women's Super Smash",
            "Super Smash Women",
            "Women's Big Bash League",
            "Women's T20 World Cup",
            "Women's Premier League",
            "Women's T20 Challenge",
        ])
    else:
        terms.extend(["Big Bash League", "T20 Blast", "T20 Max"])
    terms.extend([
        str(target_match.get("team_1") or "").strip(),
        str(target_match.get("team_2") or "").strip(),
    ])
    unique = []
    seen = set()
    for term in terms:
        key = norm(term)
        if term and key and key not in seen:
            seen.add(key)
            unique.append(term)
    return unique



def google_cricbuzz_match_candidates(player_name, target_date, player_id=None, searcher=None, *, target_match=None, target_gender="male"):
    """Search Cricbuzz player-performance pages one query at a time, newest years first."""
    name = str(player_name or "").strip()
    if not name:
        return []
    try:
        target_year = int(str(target_date)[:4])
    except (TypeError, ValueError):
        target_year = datetime.now(timezone.utc).year
    gender = canonical_gender(target_gender) or "male"
    if gender == "female":
        # Use the fixture's competition and both teams, plus women's T20
        # competitions. Never send women's players through men's-only league
        # queries; the scorecard API remains the final identity/format gate.
        queries = [
            f'site:cricbuzz.com/player-match-performance/match/ "{name}" "{term}"'
            for term in competition_search_terms(target_match, "female")
        ]
        queries.extend([
            f'site:cricbuzz.com/player-match-performance/match/ "{name}" T20 women',
            f'site:cricbuzz.com/live-cricket-scorecard/ "{name}" T20 women',
            f'site:cricbuzz.com/live-cricket-score/ "{name}" T20 women',
            f'site:cricbuzz.com/cricket-match-facts/ "{name}" T20 women scorecard',
            f'site:cricbuzz.com/live-cricket-scores/ "{name}" T20 women scorecard',
        ])
    else:
        queries = [
            f'site:cricbuzz.com/player-match-performance/match/ "{name}" "Big Bash League"',
            f'site:cricbuzz.com/player-match-performance/match/ "{name}" "T20 Blast"',
            f'site:cricbuzz.com/player-match-performance/match/ "{name}" "T20 Max"',
            f'site:cricbuzz.com/player-match-performance/match/ "{name}" T20',
            f'site:cricbuzz.com/live-cricket-scorecard/ "{name}" T20',
            f'site:cricbuzz.com/live-cricket-scorecard/ "{name}" "Big Bash League"',
            f'site:cricbuzz.com/live-cricket-score/ "{name}" T20',
            f'site:cricbuzz.com/cricket-match-facts/ "{name}" T20 scorecard',
            f'site:cricbuzz.com/live-cricket-scores/ "{name}" T20 scorecard',
            f'site:cricbuzz.com "{name}" "T20 scorecard" match',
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

    search = searcher or google_search_fetch
    unique = {}
    failures = []
    diagnostic_samples = []
    for query in queries:
        url = GOOGLE_URL + urllib.parse.urlencode({"q": query, "num": "30", "gbv": "1", "hl": "en"})
        try:
            page = search(url)
        except Exception as exc:
            classified = classify_google_search_error(exc, "Google Cricbuzz scorecard discovery")
            if classified:
                raise RuntimeError(classified) from exc
            failures.append(f"{query}: {exc}")
            continue
        body = validate_google_search_page(page, "Google Cricbuzz scorecard discovery")
        parser = GoogleCricbuzzPerformanceParser()
        parser.feed(body)
        if not parser.matches and len(diagnostic_samples) < 2:
            diagnostic_samples.append({
                "query": query, "html_chars": len(body),
                "anchor_count": len(parser.raw_hrefs),
                "cricbuzz_mentions": body.casefold().count("cricbuzz.com"),
                "href_samples": parser.raw_hrefs[:4],
            })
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
        if diagnostic_samples:
            print(f"Google Cricbuzz raw-result diagnostics for {name}: {json.dumps(diagnostic_samples, ensure_ascii=False)[:1600]}")
        details = " | ".join(failures) if failures else "Google returned no parseable Cricbuzz performance links across all query variants."
        raise RuntimeError("Google Cricbuzz match-history discovery produced no usable candidates: " + details)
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


def verified_t20_history_count(records, target_date, target_gender, player_name=None):
    """Count only rows passing shared fetched-byte verification and T20 gates."""
    return len(verified_records(
        records or [], player_name, before_date=target_date,
        target_gender=target_gender,
    ))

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
        for field in ("opponent", "competition", "venue", "format", "gender", "source", "source_url", "source_name", "source_match_id", "result", "content_sha256", "fetched_at", "match_date"):
            if not current.get(field) and row.get(field):
                current[field] = row[field]
        # Keep a scorecard's match ID, source and verification evidence as one
        # indivisible identity bundle. Different providers can use different
        # IDs for the same date/opponent/format; replacing only match_id makes
        # retained bytes appear to verify a different match.
        current_player = current.get("player_name") or (current.get("verification") or {}).get("player_name")
        incoming_player = row.get("player_name") or (row.get("verification") or {}).get("player_name")
        current_valid = bool(current.get("verification")) and verify_record(current, current_player)[0]
        incoming_valid = bool(row.get("verification")) and verify_record(row, incoming_player)[0]
        if incoming_valid and (not current_valid or evidence_priority(row) > evidence_priority(current)):
            for field in (
                "match_id", "player_name", "source", "source_url", "source_name",
                "source_match_id", "content_sha256", "fetched_at", "match_date",
                "verification",
            ):
                if row.get(field) not in (None, ""):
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
    # Prefer byte-verified scorecards before applying the ten-record report
    # window. Otherwise ten newer legacy/profile rows can crowd out verified
    # Google discoveries and keep the player's history falsely incomplete.
    values = list(merged.values())
    verified = [
        row for row in values
        if verify_record(
            row,
            row.get("player_name") or (row.get("verification") or {}).get("player_name"),
        )[0]
    ]
    unverified = [row for row in values if row not in verified]
    verified.sort(key=lambda row: str(row.get("match_date") or row.get("date") or ""), reverse=True)
    unverified.sort(key=lambda row: str(row.get("match_date") or row.get("date") or ""), reverse=True)
    return (verified + unverified)[:10]


def cricbuzz_profile_scorecard_candidates(player_name, target_date, target_gender="male", fetcher=None):
    """Use a verified Cricbuzz profile's all-matches tables when Google is blocked."""
    from scripts.fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS, make_profile_records

    known = KNOWN_PROFILE_LINKS.get(norm(player_name))
    if not known:
        return []
    player_id, slug = known
    profile_rows = make_profile_records(
        player_id, slug, player_name, target_date, [],
        target_gender=target_gender, fetcher=fetcher,
    )
    candidates = []
    seen = set()
    for row in profile_rows:
        scorecard_url = str(row.get("scorecard_url") or "").strip()
        if not scorecard_url:
            continue
        path = urllib.parse.urlsplit(scorecard_url).path
        match = re.search(r"/(?:live-cricket-scorecard|scorecard)/(\d+)(?:/|$)", path)
        if not match:
            continue
        match_id = match.group(1)
        if match_id in seen:
            continue
        seen.add(match_id)
        candidates.append({
            "match_id": match_id,
            "player_id": str(player_id),
            "scorecard_url": scorecard_url,
            "discovery_source": "Cricbuzz verified player profile match history",
        })
    return candidates


def collect_google_cricbuzz_scorecards(player, target_date, *, target_gender="male", target_match=None, searcher=None, fetcher=None):
    name = str(player.get("name") or "").strip()
    if not name:
        return 0
    try:
        from scripts.fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS
        known = KNOWN_PROFILE_LINKS.get(norm(name))
        player_id = str(known[0]) if known else None
    except Exception:
        player_id = None
    errors = []
    try:
        discovered = google_cricbuzz_match_candidates(
            name, target_date, player_id, searcher=searcher,
            target_match=target_match, target_gender=target_gender,
        )
    except Exception as exc:
        discovered = []
        errors.append("Google discovery: " + str(exc)[:300])
        print(f"Google discovery unavailable for {name}; trying verified fallback IDs: {str(exc)[:180]}")
    profile_candidates = []
    if player_id:
        try:
            profile_candidates = cricbuzz_profile_scorecard_candidates(
                name, target_date, target_gender, fetcher=fetcher,
            )
        except Exception as exc:
            errors.append("Cricbuzz profile-history fallback: " + str(exc)[:300])
            print(f"Cricbuzz profile-history fallback unavailable for {name}: {str(exc)[:180]}")
    all_discovered = list(discovered or []) + profile_candidates
    candidates = merge_known_scorecard_candidates(name, all_discovered, target_date)
    print(
        f"Google/Cricbuzz scorecard discovery for {name}: "
        f"{len(discovered)} Google IDs + {len(profile_candidates)} profile-history IDs + "
        f"{len(candidates) - len(all_discovered)} fixture fallback IDs."
    )
    fresh = []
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
            raw_bytes = raw.encode("utf-8")
            record["content_sha256"] = hashlib.sha256(raw_bytes).hexdigest()
            record["fetched_at"] = datetime.now(timezone.utc).isoformat()
            # Bind every accepted Google-discovered Cricbuzz row to the exact
            # fetched scorecard API response bytes; snippets and candidate URLs
            # alone must never satisfy the shared history validator.
            record["verification"] = build_verification(
                "cricbuzz", record["source"], raw_bytes, record["fetched_at"],
                record, name,
            )
            fresh.append(record)
        except Exception as exc:
            errors.append(f"{match_id}: {exc}")
        if len(fresh) >= 10:
            break
    if not fresh:
        if errors:
            raise RuntimeError("Google Cricbuzz scorecard retrieval failed: " + " | ".join(errors[:3]))
        raise RuntimeError(
            f"Google Cricbuzz discovery returned {len(candidates)} candidates for {name}, "
            "but none passed exact player-identity, completed-result, and T20-family verification."
        )
    print(f"Google Cricbuzz scorecard discovery for {name}: accepted {len(fresh)} scorecards; rejected {len(candidates) - len(fresh)} candidates.")

    checked_at = datetime.now(timezone.utc).isoformat()
    ordered = merge_history_records(
        player.get("recent_matches") or [], fresh,
        verified_at=player.get("history_checked_at") or checked_at,
    )
    player["recent_matches"] = ordered
    player["history_required_records"] = 10
    verified_count = verified_t20_history_count(ordered, target_date, target_gender, name)
    player["history_verified_records"] = verified_count
    if verified_count == 10:
        player["history_status"] = "complete_last_10"
    elif not (
        player.get("history_status") == "complete_career_under_10"
        and validate_player_history_coverage(player)[0] is True
    ):
        player["history_status"] = "partial_verified_history"
    player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    checked = list(player.get("history_sources_checked") or [])
    if GOOGLE_LABEL not in checked:
        checked.append(GOOGLE_LABEL)
    player["history_sources_checked"] = checked
    player["history_coverage_note"] = f"{verified_count}/10 verified T20-family scorecards after Google Cricbuzz scorecard discovery."
    return len(fresh)


GOOGLE_CHALLENGE_TERMS = (
    "unusual traffic", "recaptcha", "captcha", "consent.google.com",
    "before you continue to google", "our systems have detected",
    "automated queries", "sorry/index", "enable javascript to continue",
    "httpservice/retry/enablejs", "enable javascript", "javascript is required",
    "consent required", "traffic from your computer network",
)


def classify_google_search_error(exc, provider="Google"):
    """Return an explicit blocked/challenge reason, or None for a retryable error."""
    code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    message = str(exc).casefold()
    if code == 429 or "429" in message:
        return f"search_blocked_429: {provider} rate limited discovery."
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
    diagnostic_samples = []
    search = searcher or google_search_fetch
    for query in queries:
        url = GOOGLE_URL + urllib.parse.urlencode({"q": query, "num": "20", "gbv": "1", "hl": "en"})
        try:
            page = search(url)
        except Exception as exc:
            classified = classify_google_search_error(exc, "Google player-profile discovery")
            if classified:
                raise RuntimeError(classified) from exc
            failures.append(f"{query}: {exc}")
            continue
        body = validate_google_search_page(page, "Google player-profile discovery")
        parser = GooglePlayerProfileParser()
        parser.feed(body)
        if not parser.profiles and len(diagnostic_samples) < 2:
            diagnostic_samples.append({
                "query": query, "html_chars": len(body),
                "anchor_count": len(parser.raw_hrefs),
                "espn_mentions": body.casefold().count("espncricinfo.com"),
                "href_samples": parser.raw_hrefs[:4],
            })
        for item in parser.profiles:
            unique[item["player_id"]] = item
    if not unique:
        if diagnostic_samples:
            print(f"Google ESPN raw-result diagnostics for {name}: {json.dumps(diagnostic_samples, ensure_ascii=False)[:1600]}")
        details = " | ".join(failures) if failures else "Google returned no parseable ESPNcricinfo profile links across all query variants."
        raise RuntimeError("Google player-profile discovery produced no usable candidates: " + details)
    return list(unique.values())


def resolve_google_profile(player_name, *, searcher=None, fetcher=None):
    fetcher = fetcher or fetch
    wanted = norm(player_name)
    try:
        candidates = google_profile_candidates(player_name, searcher=searcher)
    except RuntimeError as discovery_error:
        # Google may return no parseable links even when an independently
        # reviewed ESPNcricinfo profile ID exists in the shared verified registry.
        # Treat registry entries as candidates only; fetch the page and verify
        # its visible identity before accepting the profile.
        registry_entry = PROFILE_IDS.get(wanted)
        if not registry_entry:
            raise
        player_id, slug = registry_entry
        candidates = [{
            "url": f"https://www.espncricinfo.com/cricketers/{slug}-{player_id}",
            "slug": slug,
            "player_id": str(player_id),
            "label": str(player_name),
            "registry_fallback": True,
        }]
    matches = []
    for candidate in candidates:
        try:
            html = fetcher(candidate["url"])
        except Exception:
            continue
        identity = ProfileIdentityParser()
        identity.feed(str(html or ""))
        visible = norm(" ".join(identity.identity_text))
        if wanted and wanted in visible:
            matches.append(candidate)

    # A non-empty Google result set is not proof that the correct profile was
    # found. If every returned link belongs to another player, still try the
    # reviewed registry candidate and verify its fetched page identity.
    if not matches:
        registry_entry = PROFILE_IDS.get(wanted)
        if registry_entry:
            player_id, slug = registry_entry
            fallback = {
                "url": f"https://www.espncricinfo.com/cricketers/{slug}-{player_id}",
                "slug": slug,
                "player_id": str(player_id),
                "label": str(player_name),
                "registry_fallback": True,
            }
            try:
                html = fetcher(fallback["url"])
            except Exception:
                html = ""
            identity = ProfileIdentityParser()
            identity.feed(str(html or ""))
            visible = norm(" ".join(identity.identity_text))
            if wanted and wanted in visible:
                matches.append(fallback)

    ids = {item["player_id"] for item in matches}
    if len(ids) != 1:
        raise RuntimeError("No uniquely identity-verified ESPNcricinfo profile for " + str(player_name))
    return matches[0]


def espn_scorecard_record(parsed, player_name, target_date, target_gender, source_url):
    """Create a player appearance only from the parsed individual ESPN scorecard."""
    if not isinstance(parsed, dict) or parsed.get("parser_error"):
        return None
    match = re.search(r"/scorecard/(\d+)(?:/|$)", urllib.parse.urlsplit(source_url).path)
    if not match:
        match = re.search(r"-(\d+)/full-scorecard$", urllib.parse.urlsplit(source_url).path)
    if not match:
        return None
    match_id = match.group(1)
    if str(parsed.get("match_id") or "") != match_id:
        return None
    record_format = canonical_t20_format(parsed.get("format"))
    gender = canonical_gender(parsed.get("gender"))
    if record_format not in {"T20", "T20I", "IT20"} or gender != canonical_gender(target_gender):
        return None
    match_date = str(parsed.get("match_date") or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", match_date) or match_date >= str(target_date):
        return None
    result = str(parsed.get("result") or "").strip()
    if (not result or re.search(r"\bno result\b|\babandoned\b|\bcancelled\b|\bdls\b|duckworth|revised target|rain rule", result, re.I)
            or not re.search(r"\bwon by\b|\btied\b|\btie\b|\bsuper over\b", result, re.I)
            or parsed.get("dls_applied") is True):
        return None

    innings = parsed.get("innings") or []
    teams = list(dict.fromkeys(
        str(inn.get("team") or "").strip()
        for inn in innings if str(inn.get("team") or "").strip()
    ))
    if len(teams) != 2:
        return None
    wanted = norm(player_name)
    player_teams = set()
    batting_rows = []
    bowling_rows = []
    for inn in innings:
        team = str(inn.get("team") or "").strip()
        for batter in inn.get("batters") or []:
            if norm(batter.get("name")) == wanted:
                player_teams.add(team)
                batting_rows.append(batter)
        for bowler in inn.get("bowlers") or []:
            if norm(bowler.get("name")) == wanted:
                bowling_team = next((candidate for candidate in teams if norm(candidate) != norm(team)), "")
                if not bowling_team:
                    return None
                player_teams.add(bowling_team)
                bowling_rows.append(bowler)
    if len(player_teams) != 1:
        return None
    player_team = next(iter(player_teams))
    opponent = next((team for team in teams if norm(team) != norm(player_team)), "")
    if not opponent:
        return None

    batting = (
        {
            "runs": sum(int(row.get("runs") or 0) for row in batting_rows),
            "balls": sum(int(row.get("balls") or 0) for row in batting_rows),
            "fours": sum(int(row.get("fours") or 0) for row in batting_rows),
            "sixes": sum(int(row.get("sixes") or 0) for row in batting_rows),
            "dismissal": "; ".join(str(row.get("dismissal") or "") for row in batting_rows if row.get("dismissal")),
        }
        if batting_rows else {"status": "did_not_bat"}
    )
    if bowling_rows:
        legal_balls = 0
        for row in bowling_rows:
            over_text = str(row.get("overs") or "0").split(".", 1)
            try:
                legal_balls += int(over_text[0]) * 6 + (int(over_text[1]) if len(over_text) > 1 else 0)
            except ValueError:
                return None
        conceded = sum(int(row.get("runs_conceded") or 0) for row in bowling_rows)
        wickets = sum(int(row.get("wickets") or 0) for row in bowling_rows)
        bowling = {
            "overs": f"{legal_balls // 6}.{legal_balls % 6}",
            "maidens": sum(int(row.get("maidens") or 0) for row in bowling_rows),
            "runs": conceded,
            "wickets": wickets,
            "economy": round(conceded / (legal_balls / 6), 2) if legal_balls else None,
        }
    else:
        bowling = {"status": "did_not_bowl"}

    return {
        "date": match_date,
        "match_date": match_date,
        "opponent": opponent,
        "competition": "ESPNcricinfo scorecard",
        "venue": str(parsed.get("venue_name") or ""),
        "format": record_format,
        "gender": gender,
        "source": source_url,
        "source_url": source_url,
        "source_name": "ESPNcricinfo scorecard",
        "match_id": "espn_scorecard:" + match_id,
        "player_name": player_name,
        "batting": batting,
        "bowling": bowling,
        "result": result,
        "sources": [source_url],
    }


def collect_player_history(player, target_date, *, target_gender="male", searcher=None, fetcher=None):
    name = str(player.get("name") or "").strip()
    if not name:
        return 0
    profile = resolve_google_profile(name, searcher=searcher, fetcher=fetcher)
    fetcher = fetcher or fetch
    matches_url = profile["url"].rstrip("/") + "/matches"
    rows = rows_from_html(fetcher(matches_url))
    fresh = []
    rejected = []
    errors = []
    for row in rows:
        hint = to_record(row, target_date, name, profile["player_id"], target_gender)
        if not hint or hint.get("format") not in {"T20", "T20I", "IT20"}:
            continue
        try:
            scorecard_payload = fetcher(hint["source"])
            if isinstance(scorecard_payload, bytes):
                scorecard_bytes = scorecard_payload
                scorecard_html = scorecard_payload.decode("utf-8", errors="replace")
            else:
                scorecard_html = str(scorecard_payload or "")
                scorecard_bytes = scorecard_html.encode("utf-8")
            if not scorecard_bytes:
                rejected.append(f"{hint['source']}: empty scorecard response")
                continue
            parsed = parse_espncricinfo_scorecard(scorecard_html, hint["source"])
            record = espn_scorecard_record(
                parsed, name, target_date, target_gender, hint["source"],
            )
            if not record:
                if isinstance(parsed, dict):
                    rejected.append(
                        f"{hint['source']}: parser fields "
                        f"match_id={parsed.get('match_id')!r}, format={parsed.get('format')!r}, "
                        f"gender={parsed.get('gender')!r}, date={parsed.get('match_date')!r}, "
                        f"result={parsed.get('result')!r}, innings={len(parsed.get('innings') or [])}"
                    )
                else:
                    rejected.append(f"{hint['source']}: scorecard parser returned no record")
                continue
            fetched_at = datetime.now(timezone.utc).isoformat()
            record["fetched_at"] = fetched_at
            record["content_sha256"] = hashlib.sha256(scorecard_bytes).hexdigest()
            record["verification"] = build_verification(
                "espncricinfo", record["source"], scorecard_bytes,
                fetched_at, record, name,
            )
            fresh.append(record)
        except Exception as exc:
            errors.append(f"{hint.get('source')}: {type(exc).__name__}: {exc}")

    if not fresh:
        detail = " | ".join((errors + rejected)[:3]) or "no eligible scorecard rows"
        raise RuntimeError(
            "Google-discovered ESPN profile yielded no individually parsed and identity-verified "
            f"T20-family scorecards (rows={len(rows)}; {detail})."
        )

    fetched_at = datetime.now(timezone.utc).isoformat()
    ordered = merge_history_records(
        player.get("recent_matches") or [], fresh,
        verified_at=player.get("history_checked_at") or fetched_at,
    )
    player["recent_matches"] = ordered
    player["history_required_records"] = 10
    verified_count = verified_t20_history_count(ordered, target_date, target_gender, name)
    player["history_verified_records"] = verified_count
    if verified_count == 10:
        player["history_status"] = "complete_last_10"
    elif not (
        player.get("history_status") == "complete_career_under_10"
        and validate_player_history_coverage(player)[0] is True
    ):
        player["history_status"] = "partial_verified_history"
    player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    checked = list(player.get("history_sources_checked") or [])
    if GOOGLE_LABEL not in checked:
        checked.append(GOOGLE_LABEL)
    player["history_sources_checked"] = checked
    player["history_coverage_note"] = f"{verified_count}/10 verified T20-family scorecards after Google ESPN scorecard discovery."
    return len(fresh)

def collection_failure_reason(final_count, source_errors, history_status=None, short_career_valid=False):
    """Fail closed unless ten verified rows or a fully validated short-career audit exists."""
    if int(final_count or 0) >= 10:
        return None
    if history_status == "complete_career_under_10" and short_career_valid is True:
        return None
    if source_errors:
        return " | ".join(str(error) for error in source_errors)
    return f"Only {int(final_count or 0)}/10 verified T20-family records after Cricbuzz and ESPN Google searches."


def main(searcher=None, fetcher=None):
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
            name = str(player.get("name") or "Unknown")
            records = player.get("recent_matches") or []
            short_career_valid, _ = validate_player_history_coverage(player)
            if (player.get("history_status") == "complete_career_under_10"
                    and short_career_valid is True):
                continue
            existing_verified_count = verified_t20_history_count(
                records, target_date, target_gender, name,
            )
            if existing_verified_count >= 10:
                player["history_required_records"] = 10
                player["history_verified_records"] = existing_verified_count
                player["history_status"] = "complete_last_10"
                player["history_coverage_note"] = (
                    f"{existing_verified_count}/10 independently verified T20-family scorecards."
                )
                continue
            source_errors = []
            cricbuzz_count = 0
            espn_count = 0
            try:
                cricbuzz_count = collect_google_cricbuzz_scorecards(
                    player, target_date, target_gender=target_gender, target_match=target,
                    searcher=searcher, fetcher=fetcher,
                )
            except Exception as exc:
                source_errors.append("Cricbuzz: " + str(exc))
            current_count = verified_t20_history_count(player.get("recent_matches") or [], target_date, target_gender, name)
            if current_count < 10:
                try:
                    espn_count = collect_player_history(
                        player, target_date, target_gender=target_gender,
                        searcher=searcher, fetcher=fetcher,
                    )
                except Exception as exc:
                    source_errors.append("ESPNcricinfo: " + str(exc))
            count = cricbuzz_count + espn_count
            final_count = verified_t20_history_count(player.get("recent_matches") or [], target_date, target_gender, name)
            if count:
                updated += 1
                print(f"Google player history: {name} added {count} scorecards; retained {final_count}/10.")
            short_career_valid, _ = validate_player_history_coverage(player)
            failure_reason = collection_failure_reason(
                final_count, source_errors, player.get("history_status"), short_career_valid,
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
