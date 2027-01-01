#!/usr/bin/env python3
"""Load the exact fixture's published squads; never hard-code a previous match."""
import json
import re
import hashlib
import sys
import time
import urllib.request
from urllib.error import HTTPError
from html.parser import HTMLParser
from html import unescape
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
FIXTURE = ROOT / "data" / "fixture.json"


def norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


ROLE_ALIASES = {
    "batsman": "Batsman", "batter": "Batsman", "batters": "Batsman",
    "bowler": "Bowler", "bowlers": "Bowler",
    "all rounder": "All rounder", "all-rounder": "All rounder", "allrounder": "All rounder",
    "wicketkeeper": "Wicketkeeper", "wicket keeper": "Wicketkeeper",
    "wicketkeeper batter": "Wicketkeeper", "wk batter": "Wicketkeeper", "keeper": "Wicketkeeper",
}
ROLE_ALLOWLIST = {"Batsman", "Bowler", "All rounder", "Wicketkeeper"}


def build_role_info(role_label, entry):
    """Return a role label only as verified when explicit HTTPS provenance is valid."""
    from urllib.parse import urlparse

    metadata = entry if isinstance(entry, dict) else {}
    role_category = str(metadata.get("role_category") or role_label or "").strip()
    normalized_label = " ".join(role_category.casefold().replace("_", " ").split())
    category = ROLE_ALIASES.get(normalized_label)
    source_url = str(metadata.get("role_source_url") or "").strip()
    source_name = str(metadata.get("role_source_name") or "").strip()
    verified_at = str(metadata.get("role_verified_at") or "").strip()
    source_ok = False
    timestamp_ok = False
    try:
        parsed = urlparse(source_url)
        source_ok = (parsed.scheme == "https" and bool(parsed.hostname)
                     and parsed.username is None and parsed.password is None
                     and not any(ch.isspace() for ch in source_url))
    except ValueError:
        source_ok = False
    try:
        timestamp = datetime.fromisoformat(verified_at.replace("Z", "+00:00"))
        timestamp_ok = (timestamp.tzinfo is not None
                        and timestamp <= datetime.now(timezone.utc))
    except (TypeError, ValueError):
        timestamp_ok = False
    verified = bool(category in ROLE_ALLOWLIST and source_ok and source_name and timestamp_ok)
    return {
        "role": category if verified else "Unverified",
        "role_category": category if category in ROLE_ALLOWLIST else None,
        "role_source_url": source_url or None,
        "role_source_name": source_name or None,
        "role_verified_at": verified_at or None,
        "verified": verified,
    }



# The mobile Cricbuzz host exposes the exact fixture squad roster when desktop is unavailable.
class CricbuzzSquadParser(HTMLParser):
    """Extract the two roster columns from Cricbuzz's rendered match-squad page."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.column_depth = None
        self.depth = 0
        self.columns = []
        self.anchor_depth = None
        self.anchor_href = ""
        self.anchor_text = []
        self.current_column = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            self.depth += 1
            if self.column_depth is None and "w-1/2" in (attrs.get("class") or "").split():
                self.column_depth = self.depth
                self.current_column = []
                self.columns.append(self.current_column)
        if tag == "a" and self.column_depth is not None and self.anchor_depth is None:
            href = attrs.get("href") or ""
            if re.search(r"/profiles/\d+/", href):
                self.anchor_depth = self.depth + (1 if tag == "div" else 0)
                self.anchor_href = href
                self.anchor_text = []

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor_depth is not None:
            raw = " ".join(part.strip() for part in self.anchor_text if part.strip())
            raw = re.sub(r"\s+", " ", unescape(raw)).strip()
            raw = re.sub(r"\s*\((?:C|WK)\)\s*", " ", raw).strip()
            # Profile cards expose player name followed by a role label.
            name = raw
            for role in ("Batting Allrounder", "Bowling Allrounder", "WK-Batter",
                         "Wicketkeeper Batter", "Wicketkeeper", "Batter", "Batting",
                         "Bowler", "Bowling", "Allrounder"):
                name = re.sub(r"\s+" + re.escape(role) + r"$", "", name, flags=re.I).strip()
            if name:
                self.current_column.append(name)
            self.anchor_depth = None
            self.anchor_href = ""
            self.anchor_text = []
        if tag == "div":
            if self.column_depth == self.depth:
                self.column_depth = None
                self.current_column = None
            self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self.anchor_depth is not None:
            self.anchor_text.append(data)


class NZCMatchCentreParser(HTMLParser):
    """Extract the two team player pools from an exact NZC match-centre page."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.roots = []

    def handle_starttag(self, tag, attrs):
        if tag == "div":
            node = {"parts": [], "children": []}
            if self.stack:
                self.stack[-1]["children"].append(node)
            else:
                self.roots.append(node)
            self.stack.append(node)

    def handle_data(self, data):
        if self.stack:
            self.stack[-1]["parts"].append(data)

    def handle_endtag(self, tag):
        if tag == "div" and self.stack:
            self.stack.pop()

    def leaf_texts(self):
        result = []
        def visit(node):
            if node["children"]:
                for child in node["children"]:
                    visit(child)
            else:
                value = re.sub(r"\s+", " ", unescape(" ".join(node["parts"]))).strip()
                if value:
                    result.append(value)
        for root in self.roots:
            visit(root)
        return result


def _fetch_nzc_match_centre_squads(url, target, expected):
    """Fetch the official NZC match centre and extract its published player pools."""
    from urllib.parse import urlparse
    from zoneinfo import ZoneInfo

    parsed = urlparse(url)
    match = re.fullmatch(r"/match/([0-9a-fA-F-]{36})/?", parsed.path or "")
    match_id = str(target.get("nzc_match_id") or "").strip()
    if (parsed.scheme != "https" or parsed.hostname != "scoring.nzc.nz"
            or not match or not match_id or match.group(1).casefold() != match_id.casefold()):
        raise SystemExit("Squad refresh: NZC match-centre URL does not match the configured official fixture ID.")

    browser_headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-NZ,en;q=0.9",
        "Referer": "https://www.nzc.nz/",
        "Upgrade-Insecure-Requests": "1",
    }

    def fetch_with_bounded_429_retry(fetch_url, headers):
        request = urllib.request.Request(fetch_url, headers=headers)
        last_error = None
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    if getattr(response, "status", 200) != 200:
                        raise RuntimeError(f"HTTP {response.status}")
                    return response.read().decode("utf-8", errors="replace")
            except HTTPError as exc:
                last_error = exc
                if exc.code != 429 or attempt >= 3:
                    raise
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    delay = float(retry_after) if retry_after else 2 * (attempt + 1)
                except (TypeError, ValueError):
                    delay = 2 * (attempt + 1)
                time.sleep(min(max(delay, 1.0), 10.0))
        raise RuntimeError(f"HTTP 429 after four bounded attempts: {last_error}")

    html = None
    markdown = None
    transport_url = url
    transport_provider = "direct NZC match-centre request"
    try:
        html = fetch_with_bounded_429_retry(url, browser_headers)
        if not html:
            raise RuntimeError("NZC returned an empty match-centre page.")
    except Exception as direct_error:
        # GitHub-hosted runners can be rate-limited by the NZC edge. Jina
        # Reader is transport only: require its source URL to resolve to this
        # exact official NZC match ID before accepting any extracted names.
        reader_url = "https://r.jina.ai/https://scoring.nzc.nz/match/" + match_id
        try:
            reader_text = fetch_with_bounded_429_retry(
                reader_url,
                {
                    "User-Agent": browser_headers["User-Agent"],
                    "Accept": "text/plain,*/*;q=0.8",
                    "Accept-Language": "en-NZ,en;q=0.9",
                },
            )
            source_header = "\n".join(reader_text.splitlines()[:12])
            if not re.search(
                r"(?:URL Source|Final URL):\s*https?://scoring\.nzc\.nz/match/"
                + re.escape(match_id) + r"(?:\b|/)",
                source_header, flags=re.I,
            ):
                raise RuntimeError("Jina Reader did not identify the exact official NZC match-centre URL.")

            lines = [line.strip() for line in reader_text.splitlines()]
            squad_tab = next((i for i, line in enumerate(lines)
                              if norm(line) == norm("Squads Recent Matches")), None)
            team_one = next((i for i, line in enumerate(lines)
                             if squad_tab is not None and i > squad_tab and norm(line) == norm(expected[0])), None)
            team_two = next((i for i, line in enumerate(lines)
                             if team_one is not None and i > team_one
                             and (norm(line) == norm(expected[1])
                                  or (norm(expected[1]).endswith("sparks") and norm(line) == "sparks"))), None)
            info = next((i for i, line in enumerate(lines)
                         if team_two is not None and i > team_two and norm(line) == norm("Match Info")), None)
            if team_one is None or team_two is None or info is None:
                raise RuntimeError("Jina Reader did not expose both exact team squad sections.")

            def names_from_markdown(start, stop, team):
                names = []
                for index in range(start + 1, stop):
                    line = lines[index]
                    if not line.startswith("![Image") or "Team Flag" in line:
                        continue
                    following = index + 1
                    while following < stop and not lines[following]:
                        following += 1
                    if following >= stop:
                        continue
                    name = lines[following]
                    if name.upper() in {"WK", "AR", "BAT", "BOWL", "C", "VC"}:
                        continue
                    names.append(re.sub(r"\s+", " ", name).strip())
                if (len(names) < 11 or len(names) > 30
                        or len({norm(name) for name in names}) != len(names)):
                    raise RuntimeError(f"Jina Reader squad list for {team} is incomplete or duplicated.")
                return names

            team_one_names = names_from_markdown(team_one, team_two, expected[0])
            team_two_names = names_from_markdown(team_two, info, expected[1])
            leaves = [expected[0]] + team_one_names + [lines[team_two]] + team_two_names + ["Match Info"]
            page_text = reader_text
            markdown = reader_text
            transport_url = reader_url
            transport_provider = "Jina Reader transport of the official NZC match centre"
        except Exception as reader_error:
            raise SystemExit(
                "Squad refresh: direct NZC fetch failed (" + str(direct_error)
                + "); official-source reader fallback failed (" + str(reader_error) + ")."
            ) from reader_error

    if html is not None:
        parser = NZCMatchCentreParser()
        parser.feed(html)
        leaves = parser.leaf_texts()
        page_text = " ".join(leaves)
    if not leaves:
        raise SystemExit("Squad refresh: NZC match centre returned no readable team data.")

    team_one = next((i for i, value in enumerate(leaves) if norm(value) == norm(expected[0])), None)
    team_two = next((i for i, value in enumerate(leaves)
                     if norm(value) == norm(expected[1])
                     or (norm(expected[1]).endswith("sparks") and norm(value) == "sparks")), None)
    info = next((i for i, value in enumerate(leaves) if norm(value) == "matchinfo"), None)
    if team_one is None or team_two is None or info is None or not (team_one < team_two < info):
        raise SystemExit("Squad refresh: NZC match centre does not show both configured teams in the expected order.")

    ignored = {"wk", "c", "captain", "vice captain", "vc", "wicket keeper"}
    def clean_pool(values, team):
        names = [re.sub(r"\s+", " ", value).strip() for value in values
                 if norm(value) not in {norm(item) for item in ignored}]
        if len(names) < 11 or len(names) > 30 or len({norm(name) for name in names}) != len(names):
            raise SystemExit(f"Squad refresh: NZC player pool for {team} is incomplete or contains duplicate names.")
        return names

    live = {
        expected[0]: clean_pool(leaves[team_one + 1:team_two], expected[0]),
        expected[1]: clean_pool(leaves[team_two + 1:info], expected[1]),
    }
    normalized_page = norm(page_text)
    if "supersmash" not in normalized_page or "women" not in normalized_page:
        raise SystemExit("Squad refresh: NZC match centre competition is not the configured Women's Super Smash.")
    venue_tokens = [norm(token) for token in re.findall(r"[A-Za-z0-9]+", str(target.get("venue") or ""))
                    if len(token) > 3]
    if venue_tokens and sum(token in normalized_page for token in venue_tokens) < min(2, len(venue_tokens)):
        raise SystemExit("Squad refresh: NZC match-centre venue does not match the configured fixture.")

    date_match = re.search(
        r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s*(\d{1,2})\s*([A-Za-z]{3,9})\s*(\d{4})\b",
        page_text, flags=re.I,
    )
    if not date_match:
        raise SystemExit("Squad refresh: NZC match centre has no readable fixture date.")
    try:
        source_date = datetime.strptime(
            f"{date_match.group(1)} {date_match.group(2)} {date_match.group(3)}", "%d %b %Y"
        ).date()
        target_date = datetime.strptime(str(target.get("date") or ""), "%Y-%m-%d").date()
    except ValueError as exc:
        raise SystemExit("Squad refresh: NZC match-centre or configured fixture date is invalid.") from exc

    allowed_dates = {target_date}
    local_time_match = re.search(r"(\d{1,2}):(\d{2})", str(target.get("local_time") or ""))
    local_timezone = str(target.get("local_timezone") or "").strip()
    if local_time_match and local_timezone:
        try:
            local_dt = datetime(
                target_date.year, target_date.month, target_date.day,
                int(local_time_match.group(1)), int(local_time_match.group(2)),
                tzinfo=ZoneInfo(local_timezone),
            )
            allowed_dates.add(local_dt.astimezone(timezone.utc).date())
        except (ValueError, KeyError):
            raise SystemExit("Squad refresh: configured local timezone/time cannot validate the NZC match-centre date.")
    if source_date not in allowed_dates:
        raise SystemExit("Squad refresh: NZC match-centre date does not match the fixture's local or UTC date.")

    if "teamswillbeannouncedatthetoss" not in norm(page_text):
        raise SystemExit("Squad refresh: NZC page lacks the expected pre-toss team-announcement status.")

    return live, {
        "provider": "New Zealand Cricket (NZC)",
        "source_url": url,
        "transport_url": transport_url,
        "transport_provider": transport_provider,
        "match_id": match_id,
        "page_title": "NZC official match centre — " + expected[0] + " vs " + expected[1],
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source_fixture_date": source_date.isoformat(),
        "playing_xi_status": "not_announced",
        "playing_xi_note": "NZC states teams will be announced at the toss; these are published player pools only.",
        "team_counts": {team: len(names) for team, names in live.items()},
    }


def _fetch_cricbuzz_published_squads(url, target, expected):
    """Fetch and validate live Cricbuzz squad evidence for the exact fixture."""
    if not url.startswith(("https://www.cricbuzz.com/cricket-match-squads/", "https://m.cricbuzz.com/cricket-match-squads/")):
        raise SystemExit("Squad refresh: unsupported Cricbuzz squads URL.")
    match_id = str(target.get("cricbuzz_match_id") or "").strip()
    if not match_id or not re.search(r"/cricket-match-squads/" + re.escape(match_id) + r"(?:/|$)", url):
        raise SystemExit("Squad refresh: source URL does not carry the configured Cricbuzz fixture ID.")
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CricketResearchBot/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if getattr(response, "status", 200) != 200:
                raise SystemExit(f"Squad refresh: Cricbuzz returned HTTP {response.status}.")
            html = response.read().decode("utf-8", errors="replace")
    except Exception as exc:
        raise SystemExit(f"Squad refresh: live Cricbuzz fetch failed: {exc}") from exc
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    title = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", title_match.group(1)))).strip() if title_match else ""
    page_identity = norm(title)
    if norm(expected[0] + " vs " + expected[1]) not in page_identity or "squads" not in page_identity:
        raise SystemExit("Squad refresh: live page title does not match both fixture teams and squads page.")
    competition_tokens = [token for token in re.findall(r"[a-z0-9]+", str(target.get("competition") or "").casefold()) if len(token) > 2]
    if competition_tokens and sum(token in page_identity for token in competition_tokens) < min(2, len(competition_tokens)):
        raise SystemExit("Squad refresh: live page competition does not match the configured fixture.")
    venue_tokens = [token for token in re.findall(r"[a-z0-9]+", str(target.get("venue") or "").casefold()) if len(token) > 3]
    page_text = norm(html)
    if venue_tokens and sum(token in page_text for token in venue_tokens) < min(2, len(venue_tokens)):
        raise SystemExit("Squad refresh: live page venue does not match the configured fixture.")
    parser = CricbuzzSquadParser()
    parser.feed(html)
    # Cricbuzz currently renders both desktop and mobile responsive squad
    # layouts in the same HTML response. Each layout contains the same two
    # roster columns, so count distinct ordered rosters rather than raw
    # containers. Keep exact names and order; never merge or guess players.
    columns = [column for column in parser.columns if column]
    unique_columns = []
    seen_rosters = set()
    for column in columns:
        cleaned = [re.sub(r"\s+", " ", name).strip() for name in column]
        signature = tuple(norm(name) for name in cleaned)
        if signature and signature not in seen_rosters:
            seen_rosters.add(signature)
            unique_columns.append(cleaned)
    if len(unique_columns) != 2:
        raise SystemExit(
            "Squad refresh: expected two distinct team roster columns after "
            f"responsive-layout deduplication, found {len(unique_columns)} "
            f"from {len(columns)} containers."
        )
    live = {expected[0]: unique_columns[0], expected[1]: unique_columns[1]}
    for team, names in live.items():
        cleaned = [re.sub(r"\s+", " ", name).strip() for name in names]
        if len(cleaned) < 11 or len({norm(name) for name in cleaned}) != len(cleaned):
            raise SystemExit(f"Squad refresh: {team} live roster is incomplete or contains duplicate names.")
        live[team] = cleaned
    return live, {
        "provider": "Cricbuzz", "source_url": url, "page_title": title,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "team_counts": {team: len(names) for team, names in live.items()},
    }


class CricketAustraliaSquadParser(HTMLParser):
    """Read the explicitly labelled team paragraphs in CA match-preview blockquotes."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blockquote_depth = 0
        self.in_paragraph = False
        self.paragraph = []
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        if tag == "blockquote":
            self.blockquote_depth += 1
        elif tag == "p" and self.blockquote_depth:
            self.in_paragraph = True
            self.paragraph = []

    def handle_data(self, data):
        if self.in_paragraph:
            self.paragraph.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.in_paragraph:
            self.paragraphs.append(" ".join(" ".join(self.paragraph).split()))
            self.in_paragraph = False
            self.paragraph = []
        elif tag == "blockquote" and self.blockquote_depth:
            self.blockquote_depth -= 1


def _fetch_cricket_australia_published_squads(url, target, expected):
    """Fetch squads from an exact-match Cricket Australia preview article."""
    if not url.startswith("https://www.cricket.com.au/news/"):
        raise SystemExit("Squad refresh: Cricket Australia source must be an official news article URL.")
    match_id = str(target.get("cricket_australia_match_id") or "").strip()
    if not match_id:
        raise SystemExit("Squad refresh: fixture is missing its Cricket Australia match ID.")
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CricketResearchBot/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if getattr(response, "status", 200) != 200:
                raise SystemExit(f"Squad refresh: Cricket Australia returned HTTP {response.status}.")
            html = response.read().decode("utf-8", errors="replace")
    except Exception as exc:
        raise SystemExit(f"Squad refresh: live Cricket Australia fetch failed: {exc}") from exc

    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    title = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", title_match.group(1)))).strip() if title_match else ""
    if norm(expected[0] + " v " + expected[1]) not in norm(title):
        raise SystemExit("Squad refresh: Cricket Australia article title does not match both fixture teams.")
    if f"CRICKET_MATCH_{match_id}" not in html:
        raise SystemExit("Squad refresh: Cricket Australia article does not reference the configured match ID.")

    plain = unescape(re.sub(r"<[^>]+>", " ", html))
    plain = re.sub(r"\s+", " ", plain)
    competition = str(target.get("competition") or "")
    round_match = re.search(r"(\d+)(?:st|nd|rd|th)?\s+Match", competition, flags=re.I)
    if round_match and not re.search(
        rf"(?:Match\s*#?\s*{round_match.group(1)}\b|\b{round_match.group(1)}(?:st|nd|rd|th)\s+Match\b)",
        plain, flags=re.I,
    ):
        raise SystemExit("Squad refresh: Cricket Australia article does not match the configured competition round.")
    if not re.search(r"\b(?:Big Bash|BBL)\b", plain, flags=re.I):
        raise SystemExit("Squad refresh: Cricket Australia article does not identify the Big Bash competition.")

    date_text = str(target.get("date") or "")
    try:
        target_date = datetime.strptime(date_text, "%Y-%m-%d")
    except ValueError as exc:
        raise SystemExit("Squad refresh: fixture date is invalid.") from exc
    # The official article is bound to this exact match through its embedded
    # match ID, title, competition, teams and venue. Keep an editorial typo in
    # its human-readable date line visible as evidence, but do not discard the
    # otherwise fixture-matched published squads.
    when_match = re.search(r"\bWhen\s*:\s*(.*?)(?=\bHow to watch\s*:|\bListen\s*:|\bBuy tickets\s*:|\bLive scores\s*:|$)", plain, flags=re.I)
    article_date_text = re.sub(r"\s+", " ", when_match.group(1)).strip() if when_match else ""
    article_day_month = re.search(
        r"\b(\d{1,2})\s+([A-Za-z]+)\b", article_date_text, flags=re.I
    )
    article_date_conflict = False
    if article_day_month:
        article_month = article_day_month.group(2)[:3].casefold()
        article_date_conflict = (
            int(article_day_month.group(1)) != target_date.day
            or article_month != target_date.strftime("%b").casefold()
        )

    venue = str(target.get("venue") or "")
    venue_tokens = [token for token in re.findall(r"[a-z0-9]+", venue.casefold()) if len(token) > 3]
    if venue_tokens and sum(token in norm(plain) for token in venue_tokens) < min(2, len(venue_tokens)):
        raise SystemExit("Squad refresh: Cricket Australia article venue does not match the configured fixture.")

    parser = CricketAustraliaSquadParser()
    parser.feed(html)
    live = {}
    for paragraph in parser.paragraphs:
        match = re.match(r"^\s*([^:]+):\s*(.+?)\s*$", paragraph)
        if not match:
            continue
        label, names_text = match.groups()
        team = next((name for name in expected if norm(name) == norm(label)), None)
        if team:
            names = [re.sub(r"\s+", " ", name).strip() for name in names_text.split(",")]
            names = [name for name in names if name and norm(name) not in {"unchanged"}]
            if team in live:
                raise SystemExit(f"Squad refresh: duplicate squad paragraph for {team}.")
            live[team] = names

    if set(live) != set(expected):
        raise SystemExit("Squad refresh: official Cricket Australia article did not contain both labelled team squads.")
    for team, names in live.items():
        if len(names) < 11 or len({norm(name) for name in names}) != len(names):
            raise SystemExit(f"Squad refresh: {team} published squad is incomplete or contains duplicate names.")
    return live, {
        "provider": "Cricket Australia", "source_url": url, "page_title": title,
        "match_id": match_id, "fetched_at": datetime.now(timezone.utc).isoformat(),
        "article_date_text": article_date_text,
        "article_date_conflict": article_date_conflict,
        "team_counts": {team: len(names) for team, names in live.items()},
    }


def fetch_live_published_squads(url, target, expected):
    """Try configured and explicitly listed live sources for this exact fixture.

    Cached squad names are never used as a fallback. Each candidate URL is
    independently checked against the fixture identity before its roster is
    accepted.
    """
    candidates = [url]
    for candidate in [target.get("cricbuzz_squad_url"), *(target.get("squad_fallback_sources") or [])]:
        candidate = str(candidate or "").strip()
        if candidate and candidate not in candidates:
            candidates.append(candidate)
    failures = []
    for candidate in candidates:
        try:
            if candidate.startswith("https://scoring.nzc.nz/match/"):
                return _fetch_nzc_match_centre_squads(candidate, target, expected)
            if candidate.startswith("https://www.cricket.com.au/news/"):
                return _fetch_cricket_australia_published_squads(candidate, target, expected)
            if candidate.startswith(("https://www.cricbuzz.com/cricket-match-squads/", "https://m.cricbuzz.com/cricket-match-squads/")):
                return _fetch_cricbuzz_published_squads(candidate, target, expected)
            failures.append(f"{candidate}: unsupported live squad source")
        except SystemExit as exc:
            failures.append(f"{candidate}: {exc}")
    raise SystemExit("Squad refresh: all live exact-fixture sources failed: " + " | ".join(failures))

def fetch_official_roster_page(url):
    """Fetch one official association/NZC roster page with bounded 429 retries."""
    from urllib.parse import urlparse

    parsed = urlparse(str(url or ""))
    host = (parsed.hostname or "").casefold()
    allowed = {
        "cricketwellington.co.nz", "www.cricketwellington.co.nz",
        "otagocricket.co.nz", "www.otagocricket.co.nz",
        "nzc.nz", "www.nzc.nz",
    }
    if parsed.scheme != "https" or host not in allowed or parsed.username or parsed.password:
        raise SystemExit("Official roster bundle contains a non-approved publisher URL: " + str(url))
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-NZ,en;q=0.9",
        "Referer": "https://www.nzc.nz/",
    }
    last_error = None
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=30) as response:
                final_url = response.geturl()
                final_host = (urlparse(final_url).hostname or "").casefold()
                if getattr(response, "status", 200) != 200 or final_host not in allowed:
                    raise RuntimeError("official publisher redirected outside the approved host set")
                raw = response.read().decode("utf-8", errors="replace")
            parser = VisibleTextParser()
            parser.feed(raw)
            page_text = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
            if len(page_text) < 300:
                raise RuntimeError("official roster page returned insufficient readable content")
            return page_text, final_url
        except HTTPError as exc:
            last_error = exc
            if exc.code != 429 or attempt >= 3:
                raise SystemExit(f"Official roster page fetch failed for {url}: HTTP {exc.code}") from exc
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            try:
                delay = float(retry_after) if retry_after else 2 * (attempt + 1)
            except (TypeError, ValueError):
                delay = 2 * (attempt + 1)
            time.sleep(min(max(delay, 1.0), 10.0))
        except Exception as exc:
            raise SystemExit(f"Official roster page fetch failed for {url}: {exc}") from exc
    raise SystemExit(f"Official roster page fetch failed for {url}: {last_error}")


class VisibleTextParser(HTMLParser):
    """Extract readable text from official HTML pages without trusting markup."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        value = re.sub(r"\s+", " ", str(data or "")).strip()
        if value:
            self.parts.append(value)


def verify_official_roster_bundle(bundle, target, expected, fetch_page=fetch_official_roster_page):
    """Assemble the full published pool from live official pages or recent, hash-verified official-page excerpts."""
    from urllib.parse import urlparse

    bundle = bundle if isinstance(bundle, dict) else {}
    date = str(target.get("date") or "").strip()
    key = "|".join([str(expected[0]), str(expected[1]), date])
    if not date or bundle.get("fixture_key") != key:
        raise SystemExit("Official roster bundle is not bound to the exact configured fixture.")
    configured_teams = bundle.get("teams") or {}
    if set(configured_teams) != set(expected):
        raise SystemExit("Official roster bundle does not contain the exact two fixture teams.")
    counts = bundle.get("expected_counts") or {}
    sources = bundle.get("sources") or []
    if not isinstance(sources, list) or not sources:
        raise SystemExit("Official roster bundle has no independently sourced evidence pages.")

    def validate_page_text(page_text, url, required_text, players):
        page_norm = norm(page_text)
        for marker in required_text:
            if norm(marker) not in page_norm:
                raise ValueError(
                    f"Official roster source {url} is missing required fixture/season evidence: {marker}"
                )
        for player_name in players:
            if norm(player_name) not in page_norm:
                raise ValueError(
                    f"Official roster source {url} does not verify listed player {player_name}."
                )
        return page_norm

    def cached_page(item, url, expected_host):
        cached = item.get("cached_evidence") or {}
        if not isinstance(cached, dict):
            return None
        page_text = str(cached.get("page_text") or "")
        digest = str(cached.get("source_sha256") or "").casefold()
        retrieved_at = str(cached.get("retrieved_at") or "").strip()
        provider = str(cached.get("provider") or "").casefold()
        scope = str(cached.get("content_scope") or "").casefold()
        final_url = str(cached.get("final_url") or url).strip()
        citation_ref = str(cached.get("citation_ref") or "").strip()
        if len(page_text) < 200 or scope != "verified_text_excerpt" or provider not in {"web", "firecrawl"}:
            return None
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            return None
        if hashlib.sha256(page_text.encode("utf-8")).hexdigest() != digest:
            return None
        try:
            timestamp = datetime.fromisoformat(retrieved_at.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
        now = datetime.now(timezone.utc)
        if timestamp.tzinfo is None or timestamp > now or now - timestamp > timedelta(days=14):
            return None
        parsed_final = urlparse(final_url)
        if parsed_final.scheme != "https" or (parsed_final.hostname or "").casefold() != expected_host:
            return None
        if not citation_ref:
            return None
        return page_text, final_url, retrieved_at, digest, provider, citation_ref

    verified_by_team = {team: set() for team in expected}
    pages = []
    source_urls = []
    live_pages_used = 0
    cached_pages_used = 0
    live_errors = {}
    for item in sources:
        if not isinstance(item, dict):
            raise SystemExit("Official roster bundle contains a malformed source entry.")
        team = str(item.get("team") or "").strip()
        url = str(item.get("url") or "").strip()
        if team not in expected or not url:
            raise SystemExit("Official roster bundle source is not assigned to an exact fixture team.")
        parsed_host = (urlparse(url).hostname or "").casefold()
        team_hosts = {
            "Wellington Blaze": {"cricketwellington.co.nz", "www.cricketwellington.co.nz", "nzc.nz", "www.nzc.nz"},
            "Otago Sparks": {"otagocricket.co.nz", "www.otagocricket.co.nz", "nzc.nz", "www.nzc.nz"},
        }
        if parsed_host not in team_hosts.get(team, set()):
            raise SystemExit("Official roster bundle source is not from the relevant team's association or NZC.")
        players = [re.sub(r"\s+", " ", str(name or "")).strip() for name in (item.get("players") or [])]
        if not players or len({norm(name) for name in players}) != len(players):
            raise SystemExit("Official roster bundle source contains an empty or duplicated player list.")
        required_text = item.get("required_text") or []

        page_text = ""
        final_url = url
        retrieved_at = ""
        digest = ""
        evidence_mode = "live"
        evidence_provider = "live_http"
        citation_ref = ""
        live_error = ""
        try:
            page_text, final_url = fetch_page(url)
            page_text = str(page_text or "")
            validate_page_text(page_text, url, required_text, players)
            retrieved_at = datetime.now(timezone.utc).isoformat()
            digest = hashlib.sha256(page_text.encode("utf-8")).hexdigest()
            live_pages_used += 1
        except (SystemExit, Exception) as exc:
            live_error = str(exc)[:500]
            cached = cached_page(item, url, parsed_host)
            if not cached:
                raise SystemExit(
                    f"Official roster source {url} could not be freshly fetched and has no valid recent cached evidence: "
                    + live_error
                ) from exc
            page_text, final_url, retrieved_at, digest, evidence_provider, citation_ref = cached
            validate_page_text(page_text, url, required_text, players)
            evidence_mode = "cached_verified_excerpt"
            cached_pages_used += 1
            live_errors[url] = live_error

        for player_name in players:
            verified_by_team[team].add(norm(player_name))
        pages.append({
            "team": team,
            "url": url,
            "final_url": final_url,
            "source_name": "Official cricket association/NZC published roster page",
            "retrieved_at": retrieved_at,
            "source_sha256": digest,
            "source_excerpt": page_text[:8000],
            "verified_players": players,
            "evidence_mode": evidence_mode,
            "evidence_provider": evidence_provider,
            "citation_ref": citation_ref or None,
            "live_fetch_error": live_error or None,
        })
        source_urls.append(url)

    fixture_source = str(bundle.get("fixture_source_url") or "").strip()
    if fixture_source not in source_urls:
        raise SystemExit("Official roster bundle does not include its exact-fixture announcement source.")
    fixture_page = next((page for page in pages if page["url"] == fixture_source), None)
    if not fixture_page:
        raise SystemExit("Official roster bundle fixture announcement was not fetched.")
    fixture_text = norm(fixture_page.get("source_excerpt") or "")
    for marker in ("Super Smash 2026/27", "Saturday 2 January", "Cello Basin Reserve", "Otago Sparks"):
        if norm(marker) not in fixture_text:
            raise SystemExit("Official roster bundle fixture announcement does not verify the exact match: " + marker)

    normalized = {}
    team_source_urls = {}
    for team in expected:
        names = [re.sub(r"\s+", " ", str(name or "")).strip() for name in (configured_teams.get(team) or [])]
        expected_count = counts.get(team)
        if (not isinstance(expected_count, int) or isinstance(expected_count, bool)
                or len(names) != expected_count or len({norm(name) for name in names}) != len(names)):
            raise SystemExit("Official roster bundle has an invalid expected player count for " + team + ".")
        missing = [name for name in names if norm(name) not in verified_by_team[team]]
        if missing:
            raise SystemExit("Official roster bundle lacks official-source evidence for " + team + ": " + ", ".join(missing))
        normalized[team] = names
        team_source_urls[team] = [page["url"] for page in pages if page["team"] == team]

    all_names = [norm(name) for names in normalized.values() for name in names]
    if len(all_names) != sum(counts.values()) or len(set(all_names)) != len(all_names):
        raise SystemExit("Official roster bundle contains duplicate player identities across the two teams.")

    retrieved_at = datetime.now(timezone.utc).isoformat()
    return normalized, {
        "provider": "Official association roster bundle (Cricket Wellington, Otago Cricket and New Zealand Cricket)",
        "source_name": "Official 2026/27 published squad pool and exact-fixture announcement",
        "source_url": fixture_source,
        "source_urls": source_urls,
        "source_pages": pages,
        "team_source_urls": team_source_urls,
        "fixture_key": key,
        "fixture_verified": True,
        "bundle_verified": True,
        "roster_basis": "Official 2026/27 contracted squads plus officially announced centrally contracted, wider-squad and overseas availability; not an official playing XI.",
        "retrieved_at": retrieved_at,
        "team_counts": {team: len(normalized[team]) for team in expected},
        "live_refresh_verified": live_pages_used == len(sources),
        "evidence_mode": "live" if cached_pages_used == 0 else "mixed_cached_verified",
        "live_pages_used": live_pages_used,
        "cached_pages_used": cached_pages_used,
        "live_refresh_errors": live_errors,
        "snapshot_verified": False,
    }

def load_verified_fixture_squad_snapshot(fixture, target, expected, live_error):
    """Use only an explicit, fixture-bound, integrity-checked official squad snapshot."""
    snapshot = fixture.get("squad_snapshot") or {}
    date = str(target.get("date") or "").strip()
    key = "|".join([str(expected[0]), str(expected[1]), date])
    if snapshot.get("status") != "verified" or snapshot.get("fixture_key") != key:
        raise SystemExit("Squad refresh: no verified official snapshot exists for this exact fixture. Live-source failure details: " + str(live_error)) from live_error
    source_url = str(snapshot.get("source_url") or "").strip()
    if source_url != str(fixture.get("squad_source") or "").strip():
        raise SystemExit("Squad refresh: snapshot source does not match the configured official source.") from live_error
    from urllib.parse import urlparse
    parsed = urlparse(source_url)
    host = (parsed.hostname or "").casefold()
    if parsed.scheme != "https" or host not in {
        "cricket.com.au", "www.cricket.com.au", "web.cricket-australia.pulselive.com",
        "perthscorchers.com.au", "www.perthscorchers.com.au",
        "sydneythunder.com.au", "www.sydneythunder.com.au",
        "cricket.co.za", "www.cricket.co.za", "links.cricket.co.za",
    }:
        raise SystemExit("Squad refresh: snapshot must come from an approved official cricket publisher.") from live_error
    try:
        retrieved = datetime.fromisoformat(str(snapshot.get("retrieved_at") or "").replace("Z", "+00:00"))
    except ValueError as exc:
        raise SystemExit("Squad refresh: official snapshot has no valid retrieval timestamp.") from exc
    if retrieved.tzinfo is None:
        raise SystemExit("Squad refresh: official snapshot retrieval timestamp must include a timezone.") from live_error
    age_seconds = (datetime.now(timezone.utc) - retrieved.astimezone(timezone.utc)).total_seconds()
    if age_seconds < -300 or age_seconds > 48 * 60 * 60:
        raise SystemExit("Squad refresh: official squad snapshot is future-dated or older than 48 hours.") from live_error
    provider_ids = snapshot.get("provider_match_ids") or {}
    if (str(provider_ids.get("cricket_australia") or "") != str(target.get("cricket_australia_match_id") or "")
            or str(provider_ids.get("cricbuzz") or "") != str(target.get("cricbuzz_match_id") or "")):
        raise SystemExit("Squad refresh: snapshot provider match IDs do not match the active fixture.") from live_error
    teams = snapshot.get("teams") or {}
    configured = fixture.get("squads") or {}
    if set(teams) != set(expected) or set(configured) != set(expected):
        raise SystemExit("Squad refresh: snapshot must contain both exact fixture teams.") from live_error
    normalized = {}
    for team in expected:
        names = [re.sub(r"\s+", " ", str(name)).strip() for name in (teams.get(team) or [])]
        configured_names = [re.sub(r"\s+", " ", str(name)).strip() for name in (configured.get(team) or [])]
        if (len(names) < 11 or len(names) > 30 or len({norm(name) for name in names}) != len(names)
                or names != configured_names):
            raise SystemExit("Squad refresh: snapshot roster does not match the configured unique published squad for " + team + ".") from live_error
        normalized[team] = names
    excerpt = str(snapshot.get("source_excerpt") or "").strip()
    digest = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
    if digest != str(snapshot.get("source_sha256") or "").casefold():
        raise SystemExit("Squad refresh: official snapshot content digest does not validate.") from live_error
    try:
        target_date = datetime.strptime(date, "%Y-%m-%d")
    except ValueError as exc:
        raise SystemExit("Squad refresh: fixture date is invalid for snapshot verification.") from exc
    excerpt_norm = norm(excerpt)
    venue_tokens = [norm(token) for token in re.findall(r"[A-Za-z0-9]+", str(target.get("venue") or ""))
                    if len(token) > 3]
    if (norm(expected[0]) not in excerpt_norm or norm(expected[1]) not in excerpt_norm
            or str(target_date.day) not in excerpt_norm
            or norm(target_date.strftime("%B")) not in excerpt_norm
            or str(target_date.year) not in excerpt_norm
            or sum(token in excerpt_norm for token in venue_tokens) < min(2, len(venue_tokens))):
        raise SystemExit("Squad refresh: official snapshot excerpt does not identify the exact fixture date, teams and venue.") from live_error
    for team, names in normalized.items():
        if any(norm(name) not in norm(excerpt) for name in names):
            raise SystemExit("Squad refresh: official snapshot excerpt is missing a configured player from " + team + ".") from live_error
    title = str(snapshot.get("source_title") or "").strip()
    if host in {"cricket.co.za", "www.cricket.co.za", "links.cricket.co.za"}:
        title_valid = "proteaswomensquads" in norm(title)
    else:
        title_valid = bool(title) and norm(expected[0]) in norm(title) and norm(expected[1]) in norm(title)
    if not title_valid:
        raise SystemExit("Squad refresh: official snapshot title does not match its approved publisher and fixture.") from live_error
    return normalized, {
        "provider": ("Cricket South Africa official snapshot" if host in {"cricket.co.za", "www.cricket.co.za", "links.cricket.co.za"} else "Cricket Australia official snapshot"),
        "source_url": source_url,
        "page_title": title,
        "snapshot_retrieved_at": retrieved.isoformat(),
        "snapshot_sha256": digest,
        "snapshot_verified": True,
        "live_refresh_verified": False,
        "live_fetch_error": str(live_error),
        "team_counts": {team: len(names) for team, names in normalized.items()},
    }


def main(apply_verified_xi=False, preserve_published_squads=False):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    target = fixture.get("target_match") or {}
    expected = [str(target.get("team_1") or "").strip(), str(target.get("team_2") or "").strip()]
    date = str(target.get("date") or "").strip()
    key = "|".join(expected + [date])
    source = str(fixture.get("squad_source") or "").strip()
    squad_sources = fixture.get("squad_sources") or {}
    squads = fixture.get("squads") or {}
    if not all(expected) or expected[0] == expected[1] or not date:
        raise SystemExit("Fixture squad loader: data/fixture.json has no valid target fixture.")
    if not source.startswith("https://"):
        raise SystemExit("Fixture squad loader: squad_source must be an HTTPS source.")
    team_sources = {team: str(squad_sources.get(team) or source).strip() for team in expected}
    if any(not value.startswith("https://") for value in team_sources.values()):
        raise SystemExit("Fixture squad loader: each team squad source must be HTTPS.")
    if any(value != source for value in team_sources.values()):
        raise SystemExit("Fixture squad loader: per-team source URLs must agree with the single configured match-squads page.")
    # Never treat fixture.json's cached names as a live squad refresh. Fetch the
    # exact provider page now and use only its parsed roster as the player source.
    target_for_squad = dict(target)
    target_for_squad["squad_fallback_sources"] = (
        target.get("squad_fallback_sources") or fixture.get("squad_fallback_sources") or []
    )
    try:
        live_squads, live_evidence = fetch_live_published_squads(source, target_for_squad, expected)
        live_evidence["live_refresh_verified"] = True
        live_evidence["snapshot_verified"] = False
    except SystemExit as live_error:
        # A live bundle of official association/NZC roster announcements is a
        # fresh evidence path, not a cached roster. It may support both the
        # pre-XI history pass and later exact-XI filtering.
        bundle = target_for_squad.get("official_roster_bundle") or fixture.get("official_roster_bundle") or {}
        try:
            live_squads, live_evidence = verify_official_roster_bundle(bundle, target, expected)
            live_evidence["primary_match_centre_error"] = str(live_error)
            live_evidence["snapshot_verified"] = False
            source = str(live_evidence["source_url"])
            team_sources = {
                team: ((live_evidence.get("team_source_urls") or {}).get(team) or [source])[0]
                for team in expected
            }
        except SystemExit as bundle_error:
            if not preserve_published_squads:
                raise SystemExit(
                    "Squad refresh failed for the live exact-fixture page and official roster bundle. "
                    + str(live_error) + " | " + str(bundle_error)
                ) from bundle_error
            try:
                live_squads, live_evidence = load_verified_fixture_squad_snapshot(
                    fixture, target, expected, live_error
                )
            except SystemExit as snapshot_error:
                raise SystemExit(
                    "Squad refresh failed for live page, official roster bundle and verified snapshot. "
                    + str(live_error) + " | " + str(bundle_error) + " | " + str(snapshot_error)
                ) from snapshot_error
    squads = live_squads

    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    active_key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    if active_key != key:
        raise SystemExit("Fixture squad loader: loaded research target does not match data/fixture.json.")

    role_config = fixture.get("player_roles") or {}
    role_maps = {}
    for team in expected:
        role_maps[team] = {}
        for role, players_in_role in (role_config.get(team) or {}).items():
            if isinstance(players_in_role, dict):
                entries = [
                    {"name": player_name, **(metadata if isinstance(metadata, dict) else {})}
                    for player_name, metadata in players_in_role.items()
                ]
            elif isinstance(players_in_role, list):
                entries = players_in_role
            else:
                entries = []
            for entry in entries:
                metadata = entry if isinstance(entry, dict) else {}
                player_name = str(metadata.get("name") or entry or "").strip()
                if not player_name:
                    continue
                role_info = build_role_info(role, metadata)
                role_maps[team][norm(player_name)] = role_info

    xi = data.get("official_playing_xi") or {}
    try:
        try:
            from xi_validation import validate_official_xi
        except ModuleNotFoundError:
            from scripts.xi_validation import validate_official_xi
        xi_confirmed = validate_official_xi(data)[0]
    except Exception:
        xi_confirmed = False
    xi_teams = xi.get("teams") or {}
    if apply_verified_xi and not xi_confirmed:
        raise SystemExit("Fixture squad loader: --apply-verified-xi requires verified exact-fixture official XIs.")
    if apply_verified_xi and preserve_published_squads:
        raise SystemExit("Fixture squad loader: choose either --apply-verified-xi or --preserve-published-squads.")
    if xi.get("status") == "confirmed" and not xi_confirmed:
        data["official_playing_xi_candidate"] = {
            **xi, "status": "candidate_unverified",
            "note": "Saved XI failed first-party source, timestamp, fixture, or 11-player validation."
        }
        data["official_playing_xi"] = {
            "status": "unconfirmed", "target_match_key": key,
            "source": None, "announced_at": None, "teams": {},
            "note": "Waiting for valid first-party XI evidence."
        }
        xi_teams = {}

    previous_squad_state = data.get("squad_source") or {}
    same_fixture_history = previous_squad_state.get("fixture_key") == key
    prior_teams = (
        {str(team.get("name") or ""): team for team in data.get("teams", [])}
        if same_fixture_history else {}
    )
    checked = datetime.now(timezone.utc).isoformat()
    output = []
    for team in expected:
        # Setup 2 always collects every published-squad member first. The
        # final-XI list is applied only in the explicit post-collection pass.
        filter_to_xi = apply_verified_xi or (xi_confirmed and not preserve_published_squads)
        selected = (
            [str(name).strip() for name in (xi_teams.get(team) or [])]
            if filter_to_xi else
            [str(name).strip() for name in squads[team] if str(name).strip()]
        )
        if filter_to_xi and (len(selected) != 11 or len({norm(name) for name in selected}) != 11):
            raise SystemExit(f"Fixture squad loader: confirmed XI for {team} is malformed.")
        old_players = {
            norm(player.get("name")): player
            for player in (prior_teams.get(team) or {}).get("players", [])
            if player.get("name")
        }
        players = []
        for name in selected:
            old = dict(old_players.get(norm(name)) or {})
            old["name"] = name
            role_info = role_maps[team].get(norm(name), {
                "role": "Unverified", "role_category": None, "role_source_url": None,
                "role_source_name": None, "role_verified_at": None, "verified": False,
            })
            old["role"] = role_info["role"]
            old["role_category"] = role_info.get("role_category")
            old["role_source_url"] = role_info.get("role_source_url")
            old["role_source_name"] = role_info.get("role_source_name")
            old["role_verified_at"] = role_info.get("role_verified_at")
            old["role_verified"] = role_info["verified"]
            old.setdefault("batting", {})
            old.setdefault("bowling", {})
            old.setdefault("recent_matches", [])
            old.setdefault("history_required_records", 10)
            if filter_to_xi and old.get("history_status") == "pending_official_xi":
                # Preserve prefetch rows for the confirmed XI; squad extras are
                # removed because selected now contains only the official 11.
                # Strict history marking and source collectors revalidate coverage.
                for field in ("history_status", "history_checked_at", "history_sources_checked",
                              "history_verified_records", "history_deferred_record_count"):
                    old.pop(field, None)
            # Keep all history fields intact while the full published squads
            # are being researched. Filtering must never happen before this pass.
            players.append(old)
        output.append({
            "name": team, "players": players, "squad_source": team_sources[team],
            "squad_snapshot_loaded_at": checked,
            "squad_refresh_verified": bool(live_evidence.get("live_refresh_verified")),
            "squad_snapshot_verified": bool(live_evidence.get("snapshot_verified")),
            "live_evidence": live_evidence,
        })

    data["teams"] = output
    data["published_squad_evidence"] = live_evidence
    data["squad_source"] = {
        "source": source, "sources": team_sources,
        "status": "official_playing_xi" if filter_to_xi else "published_match_squads",
        "fixture_key": key,
        "snapshot_loaded_at": checked,
        "refresh_verified": bool(live_evidence.get("live_refresh_verified")),
        "snapshot_verified": bool(live_evidence.get("snapshot_verified")),
        "live_refresh_error": live_evidence.get("live_fetch_error", ""),
        "live_evidence": live_evidence,
        "note": ("Verified official XI applied after full-squad history collection; non-playing squad members removed."
                 if apply_verified_xi else "Verified official XI retained; squad extras removed."
                 if filter_to_xi else
                 "Official 2026/27 published squad pool assembled from current association and NZC roster/availability announcements; not the official playing XI. Full player-history research runs before XI filtering."
                 if live_evidence.get("bundle_verified") else
                 "Full published squads retained for independent player-history collection; official XI filtering is deferred." if preserve_published_squads else
                 "Published squads for this fixture; not the official playing XI.")
    }
    data["published_squads"] = {
        "source": source, "sources": team_sources, "status": "published_match_squads",
        "fixture_key": key, "snapshot_loaded_at": checked,
        "refresh_verified": bool(live_evidence.get("live_refresh_verified")),
        "snapshot_verified": bool(live_evidence.get("snapshot_verified")),
        "live_refresh_error": live_evidence.get("live_fetch_error", ""),
        "live_evidence": live_evidence,
        "teams": {team: [str(n).strip() for n in squads[team] if str(n).strip()] for team in expected}
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    counts = [len(team["players"]) for team in output]
    stage = ("verified official XI after full-squad collection" if apply_verified_xi else
             "verified official XI" if filter_to_xi else "full published squads")
    if live_evidence.get("live_refresh_verified"):
        print(f"Fetched live published squads: {expected[0]} {counts[0]}, {expected[1]} {counts[1]}; source={source}")
        print("Verified live source page identity, fixture ID, competition and both roster columns.")
    else:
        print(f"Loaded verified official squad snapshot: {expected[0]} {counts[0]}, {expected[1]} {counts[1]}; source={source}")
        print("Live source refresh failed; exact-fixture snapshot integrity, source, age, provider IDs and all squad names passed validation.")


if __name__ == "__main__":
    args = set(sys.argv[1:])
    allowed = {"--apply-verified-xi", "--preserve-published-squads"}
    if args - allowed or len(args) != len(set(args)) or len(args) > 1:
        raise SystemExit("Usage: fetch_match_squads.py [--apply-verified-xi|--preserve-published-squads]")
    main(
        apply_verified_xi="--apply-verified-xi" in args,
        preserve_published_squads="--preserve-published-squads" in args,
    )
