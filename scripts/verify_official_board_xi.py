#!/usr/bin/env python3
"""Verify a configured official ICC/board page against a fixture-bound XI candidate.

A candidate must be supplied in data/research.json as official_playing_xi_candidate
with source URL, announced_at, target_match_key, and team lists. This adapter fetches
that exact page and requires the official page's visible text to contain each name.
It never manufactures announcement times or team names.
"""
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
ALLOWED_HOSTS = (
    # International governing body and national boards.
    "icc-cricket.com", "bcci.tv", "ecb.co.uk", "pcb.com.pk",
    "cricket.co.za", "nzc.nz", "windiescricket.com",
    "tigercricket.com.bd", "srilankacricket.lk", "cricket.af",
    "cricketireland.ie", "afghanistancricket.net", "zimcricket.org",
    "kncb.nl", "hkcricket.org", "cricketnepal.org.np", "cricketmalaysia.com",
    "cricketnamibia.com", "cricketscotland.com", "emiratescricket.com",
    "usacricket.org", "ugandacricket.com",
    # Official franchise/competition sites already supported by the project.
    "cricket.com.au", "bigbash.com.au", "bplt20.com.bd", "sa20.co.za", "bcb.bd", "bcb.com.bd", "nzcricket.co.nz",
    "gulfgiants.com", "dubaicapitals.com", "ilt20.ae",
    "perthscorchers.com.au", "hobarthurricanes.com.au",
)

class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip:
            self.skip -= 1
    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

def valid_official_url(url):
    try:
        p = urlparse(str(url or ""))
        host = (p.hostname or "").casefold().rstrip(".")
        return p.scheme == "https" and not p.username and not p.password and any(
            host == allowed or host.endswith("." + allowed) for allowed in ALLOWED_HOSTS
        )
    except ValueError:
        return False

def valid_timestamp(value):
    try:
        stamp = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        return stamp.tzinfo is not None and stamp.utcoffset() is not None and stamp <= datetime.now(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return False

def norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def visible_name_match(visible_text, player_name):
    """Match a complete normalized name, not a substring of another name."""
    text = re.sub(r"[^a-z0-9]+", " ", str(visible_text or "").casefold()).strip()
    name = re.sub(r"[^a-z0-9]+", " ", str(player_name or "").casefold()).strip()
    if not name:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", text) is not None


def page_confirms_playing_xi(visible_text, team_names):
    """Require an explicit XI heading and both fixture teams on the official page."""
    text = str(visible_text or "")
    has_xi_heading = re.search(
        r"\b(?:playing\s+(?:xi|11)|starting\s+(?:xi|11)|confirmed\s+(?:xi|11))\b",
        text, re.I,
    ) is not None
    return has_xi_heading and all(visible_name_match(text, team) for team in team_names)

class ICCPlayingXIParser(HTMLParser):
    """Read only ICC match-centre player links under an explicit Playing XI label."""
    def __init__(self, team_names):
        super().__init__(convert_charrefs=True)
        self.team_lookup = {norm(name): name for name in team_names}
        self.current_team = None
        self.heading_parts = None
        self.label_parts = None
        self.anchor_parts = None
        self.anchor_href = ""
        self.playing_xi_section = False
        self.players = {name: [] for name in team_names}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())
        if tag == "h3" and "si-team-name" in classes:
            self.heading_parts = []
        elif tag == "label" and "si-title" in classes:
            self.label_parts = []
        elif tag == "a" and "si-player-name-wrap" in classes:
            self.anchor_parts = []
            self.anchor_href = attrs.get("href") or ""

    def handle_data(self, data):
        if self.heading_parts is not None:
            self.heading_parts.append(data)
        if self.label_parts is not None:
            self.label_parts.append(data)
        if self.anchor_parts is not None:
            self.anchor_parts.append(data)

    def handle_endtag(self, tag):
        if tag == "h3" and self.heading_parts is not None:
            heading = " ".join(" ".join(self.heading_parts).split())
            team = self.team_lookup.get(norm(heading))
            if team:
                self.current_team = team
            self.heading_parts = None
        elif tag == "label" and self.label_parts is not None:
            label = " ".join(" ".join(self.label_parts).split())
            self.playing_xi_section = re.search(
                r"\b(?:playing\s*(?:xi|11)|starting\s*(?:xi|11)|confirmed\s*(?:xi|11))\b",
                label, re.I,
            ) is not None
            self.label_parts = None
        elif tag == "a" and self.anchor_parts is not None:
            name = " ".join(" ".join(self.anchor_parts).split())
            name = re.sub(r"\s*\((?:c|vc|wk|captain|wicketkeeper)\)", "", name, flags=re.I).strip()
            href = self.anchor_href
            host = (urlparse(href).hostname or "").casefold() if href else ""
            if (self.playing_xi_section and self.current_team and name
                    and (host == "icc-cricket.com" or host.endswith(".icc-cricket.com"))):
                self.players[self.current_team].append(name)
            self.anchor_parts = None
            self.anchor_href = ""


def icc_match_url(match):
    candidates = [match.get("icc_match_url")]
    candidates.extend(match.get("sources") or [])
    for value in candidates:
        url = str(value or "").strip()
        if not url:
            continue
        parsed = urlparse(url)
        host = (parsed.hostname or "").casefold()
        if (parsed.scheme == "https" and (host == "icc-cricket.com" or host.endswith(".icc-cricket.com"))
                and re.match(r"^/matches/\d+/", parsed.path)):
            return url
    return ""


def fetch_official_page(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status))
        return response.read().decode("utf-8", "replace"), response.geturl()


def discover_icc_official_xi(match, data, fetcher=fetch_official_page):
    """Confirm XI only when ICC's exact-match page visibly labels 11 players per team."""
    url = icc_match_url(match)
    if not url or not valid_official_url(url):
        return None
    page, final_url = fetcher(url)
    final_host = (urlparse(final_url).hostname or "").casefold()
    if (not valid_official_url(final_url)
            or not (final_host == "icc-cricket.com" or final_host.endswith(".icc-cricket.com"))):
        return None

    expected = (str(match.get("team_1") or ""), str(match.get("team_2") or ""))
    date = str(match.get("date") or "")
    visible = VisibleText()
    visible.feed(page)
    visible_text = " ".join(visible.parts)
    try:
        day = datetime.strptime(date, "%Y-%m-%d")
        date_pattern = rf"\b{day.day}(?:st|nd|rd|th)?\s+{day.strftime('%B')}\s+{day.year}\b"
    except ValueError:
        return None
    if (not all(visible_name_match(visible_text, team) for team in expected)
            or not re.search(date_pattern, visible_text, re.I)
            or not page_confirms_playing_xi(visible_text, expected)):
        return None

    parser = ICCPlayingXIParser(expected)
    parser.feed(page)
    try:
        from scripts.player_name_aliases import canonical_player_name
    except ImportError:
        from player_name_aliases import canonical_player_name

    roster_lookup = {}
    for team in data.get("teams") or []:
        team_name = str(team.get("name") or "")
        roster_lookup[team_name] = {}
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            key = canonical_player_name(name)
            if name and key:
                roster_lookup[team_name].setdefault(key, []).append(name)

    confirmed = {}
    for team in expected:
        resolved = []
        for name in parser.players.get(team, []):
            key = canonical_player_name(name)
            candidates = roster_lookup.get(team, {}).get(key, [])
            if len(candidates) != 1:
                return None
            resolved.append(candidates[0])
        if len(resolved) != 11 or len({canonical_player_name(n) for n in resolved}) != 11:
            return None
        confirmed[team] = resolved

    observed = datetime.now(timezone.utc).isoformat()
    return {
        "status": "confirmed",
        "target_match_key": "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date")),
        "source": final_url,
        "source_type": "official_live_scorecard",
        "announced_at": None,
        "observed_at": observed,
        "teams": confirmed,
        "verification_method": "ICC official match centre: exact fixture date and teams matched; explicit Playing XI section contained exactly 11 roster-matched players per team.",
        "verified_at": observed,
    }


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}

    # Prefer the fixture-bound Cricket Australia live scorecard API. Unlike
    # squad/news pages, it exposes the actual match participant roster after
    # the toss, including team IDs and the twelfth-man flag.
    try:
        from cricket_australia_xi import discover_official_xi
        ca_xi = discover_official_xi(match)
        if ca_xi:
            data["official_playing_xi"] = ca_xi
            data.pop("official_playing_xi_candidate", None)
            DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print("Cricket Australia official scorecard confirmed both 11-player XIs for this exact fixture.")
            return 0
        print("Cricket Australia scorecard has not exposed exactly 11 players per team yet; checking configured board candidate.")
    except Exception as exc:
        print("Cricket Australia XI discovery unavailable; checking configured board candidate: " + str(exc), file=sys.stderr)
    try:
        icc_xi = discover_icc_official_xi(match, data)
        if icc_xi:
            data["official_playing_xi"] = icc_xi
            data.pop("official_playing_xi_candidate", None)
            DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print("ICC official match centre confirmed exactly 11 roster-matched players per team for this fixture.")
            return 0
        print("ICC match centre does not yet expose an explicit verified Playing XI for this exact fixture.")
    except Exception as exc:
        print("ICC official match-centre XI discovery unavailable: " + str(exc), file=sys.stderr)

    key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    candidate = data.get("official_playing_xi_candidate") or {}
    if candidate.get("target_match_key") != key:
        print("No ICC/board XI candidate bound to the active fixture; no changes.")
        return 0
    source = candidate.get("source") or candidate.get("source_url")
    announced_at = candidate.get("announced_at")
    teams = candidate.get("teams") or {}
    if not valid_official_url(source) or not valid_timestamp(announced_at):
        print("Official-page candidate lacks an approved HTTPS board domain or explicit timezone-aware announcement timestamp; XI remains unconfirmed.")
        return 0
    expected = (str(match.get("team_1") or ""), str(match.get("team_2") or ""))
    for team in expected:
        names = [str(n).strip() for n in teams.get(team, []) if str(n).strip()]
        if len(names) != 11 or len({norm(n) for n in names}) != 11:
            print("Candidate XI invalid for " + team + "; retaining unconfirmed status.")
            return 0
    request = urllib.request.Request(source, headers={
        "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError("HTTP " + str(response.status))
            final_url = response.geturl()
            if not valid_official_url(final_url):
                raise RuntimeError("Redirect left the approved official-board host allowlist")
            page = response.read().decode("utf-8", "replace")
    except Exception as exc:
        print("Official ICC/board page fetch unavailable; XI remains unconfirmed: " + str(exc), file=sys.stderr)
        return 0
    parser = VisibleText()
    parser.feed(page)
    text = " ".join(parser.parts)
    if not page_confirms_playing_xi(text, expected):
        print("Official page does not visibly identify a Playing XI for both target teams; XI remains unconfirmed.")
        return 0
    absent = [name for team in expected for name in teams[team] if not visible_name_match(text, name)]
    if absent:
        print("Official page did not visibly verify all 22 candidate names; XI remains unconfirmed. Missing names: " + ", ".join(absent[:8]))
        return 0
    data["official_playing_xi"] = {
        "status": "confirmed",
        "target_match_key": key,
        "source": source,
        "announced_at": announced_at,
        "teams": {team: list(teams[team]) for team in expected},
        "verification_method": "Fetched approved official ICC/board webpage; all 22 names matched visible page text.",
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Official ICC/board page matched all 22 names for this fixture; XI provenance saved.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
