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
    "icc-cricket.com", "bcci.tv", "scores-bcci.epicon.in", "bccitv-widget.epicon.in", "ecb.co.uk", "pcb.com.pk",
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


class RenderedBoardXIParser(HTMLParser):
    """Extract XI names from rendered HTML team panels, not page-wide name mentions."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = {"tag": "root", "attrs": {}, "children": [], "text": []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": dict(attrs), "children": [], "text": []}
        self.stack[-1]["children"].append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        if self.stack:
            self.stack[-1]["text"].append(data)

    @staticmethod
    def node_text(node):
        parts = list(node.get("text") or [])
        attrs = node.get("attrs") or {}
        # Board widgets may render player names in image alt text or labels.
        for field in ("alt", "title", "aria-label", "data-name", "data-player-name"):
            value = str(attrs.get(field) or "").strip()
            if value:
                parts.append(value)
        for child in node.get("children") or []:
            parts.append(RenderedBoardXIParser.node_text(child))
        return " ".join(" ".join(parts).split())

    @staticmethod
    def classes(node):
        return set(str((node.get("attrs") or {}).get("class") or "").casefold().split())

    def walk(self, node):
        yield node
        for child in node.get("children") or []:
            yield from self.walk(child)

    def names_in_panel(self, panel):
        names = []
        for node in self.walk(panel):
            classes = self.classes(node)
            tag = node.get("tag")
            href = str((node.get("attrs") or {}).get("href") or "").casefold()
            name_class = bool(classes & {
                "player-name", "playername", "player_name", "xi-player",
                "lineup-player", "squad-player-name", "playing-xi-player",
            })
            player_link = tag == "a" and ("/player" in href or "/players/" in href or "player" in classes)
            if not (name_class or player_link):
                continue
            name = self.node_text(node)
            name = re.sub(r"\s*\((?:c|vc|wk|captain|wicketkeeper)\)", "", name, flags=re.I).strip()
            if name and name not in names:
                names.append(name)
        return names

    def extract_team_xi(self, expected_teams):
        output = {team: [] for team in expected_teams}
        xi_classes = {
            "playing-xi", "playingxi", "playing-11", "playing11", "xi-list",
            "playing-xi-list", "lineup", "team-lineup", "starting-xi",
        }
        for node in self.walk(self.root):
            classes = self.classes(node)
            text = self.node_text(node)
            explicit_container = bool(classes & xi_classes)
            explicit_heading = re.search(
                r"\b(?:playing\s*(?:xi|11)|starting\s*(?:xi|11)|confirmed\s*(?:xi|11))\b",
                text, re.I,
            )
            if not explicit_container and not (explicit_heading and any("team" in token for token in classes)):
                continue
            names = self.names_in_panel(node)
            if len(names) != 11:
                continue
            for team in expected_teams:
                if visible_name_match(text, team) and not output[team]:
                    output[team] = names
        return output


def extract_rendered_board_xi(page, expected_teams):
    parser = RenderedBoardXIParser()
    parser.feed(page)
    teams = parser.extract_team_xi(expected_teams)
    if any(len(teams.get(team) or []) != 11 for team in expected_teams):
        return None
    if any(len({norm(name) for name in teams[team]}) != 11 for team in expected_teams):
        return None
    return teams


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
        "status": "candidate_unconfirmed",
        "target_match_key": "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date")),
        "source": final_url,
        "source_type": "official_live_scorecard",
        "announced_at": None,
        "observed_at": observed,
        "teams": confirmed,
        "verification_method": "ICC official match centre: exact fixture date and teams matched; explicit Playing XI section contained exactly 11 roster-matched players per team. Announcement timestamp is not exposed, so this remains an unconfirmed candidate and cannot authorize report delivery.",
        "verified_at": observed,
    }


def fixture_board_candidate(match, candidate=None):
    """Resolve an approved BCCI scorecard URL bound to the active fixture."""
    key = "|".join(str(match.get(field) or "") for field in ("team_1", "team_2", "date"))
    candidate = dict(candidate or {})
    if candidate.get("target_match_key") == key and candidate.get("source"):
        return candidate
    source = str(match.get("bcci_match_url") or match.get("board_scorecard_url") or "").strip()
    if not source or not valid_official_url(source):
        return None
    host = (urlparse(source).hostname or "").casefold()
    if host != "bcci.tv" and not host.endswith(".bcci.tv"):
        return None
    return {
        "target_match_key": key, "source": source,
        "source_type": "official_live_scorecard", "announced_at": None, "teams": {},
    }


def store_if_valid_official_xi(data, xi):
    """Persist an XI only when the shared strict validator accepts its full provenance."""
    try:
        from scripts.xi_validation import validate_official_xi
    except ImportError:
        from xi_validation import validate_official_xi
    candidate_data = dict(data)
    candidate_data["official_playing_xi"] = xi
    valid, reason = validate_official_xi(candidate_data)
    if not valid:
        data.pop("official_playing_xi", None)
        print("Official XI rejected by shared readiness validator: " + str(reason))
        return False
    data["official_playing_xi"] = xi
    data.pop("official_playing_xi_candidate", None)
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}

    # Prefer the fixture-bound Cricket Australia live scorecard API. Unlike
    # squad/news pages, it exposes the actual match participant roster after
    # the toss, including team IDs and the twelfth-man flag.
    try:
        from bcci_scorecard_xi import discover_official_xi as discover_bcci_xi
        bcci_xi = discover_bcci_xi(match, data)
        if bcci_xi:
            if store_if_valid_official_xi(data, bcci_xi):
                print("BCCI official scorecard API confirmed both XIs with valid announcement provenance.")
                return 0
            data["official_playing_xi_candidate"] = bcci_xi
            DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("BCCI scorecard API does not yet expose verified 11-player lists; checking other official sources.")
    except Exception as exc:
        print("BCCI official scorecard API XI discovery unavailable; continuing: " + str(exc), file=sys.stderr)
    try:
        from cricket_australia_xi import discover_official_xi
        ca_xi = discover_official_xi(match)
        if ca_xi:
            if store_if_valid_official_xi(data, ca_xi):
                print("Cricket Australia official scorecard confirmed both XIs with valid announcement provenance.")
                return 0
            data["official_playing_xi_candidate"] = ca_xi
            DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Cricket Australia scorecard has not exposed exactly 11 players per team yet; checking configured board candidate.")
    except Exception as exc:
        print("Cricket Australia XI discovery unavailable; checking configured board candidate: " + str(exc), file=sys.stderr)
    try:
        icc_xi = discover_icc_official_xi(match, data)
        if icc_xi:
            if store_if_valid_official_xi(data, icc_xi):
                print("ICC official match centre confirmed both XIs with valid announcement provenance.")
                return 0
            data["official_playing_xi_candidate"] = icc_xi
            DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("ICC match centre does not yet expose an explicit verified Playing XI for this exact fixture.")
    except Exception as exc:
        print("ICC official match-centre XI discovery unavailable: " + str(exc), file=sys.stderr)

    key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    candidate = fixture_board_candidate(match, data.get("official_playing_xi_candidate"))
    if not candidate or candidate.get("target_match_key") != key:
        print("No approved fixture-bound official board scorecard URL is configured; XI remains unconfirmed.")
        return 0
    source = candidate.get("source") or candidate.get("source_url")
    announced_at = candidate.get("announced_at")
    source_type = str(candidate.get("source_type") or "")
    teams = candidate.get("teams") or {}
    if not valid_official_url(source) or (announced_at and not valid_timestamp(announced_at)):
        print("Official-page candidate lacks an approved HTTPS board domain or a valid explicit announcement timestamp; XI remains unconfirmed.")
        return 0
    if not announced_at and source_type != "official_live_scorecard":
        print("XI candidate has no explicit announcement timestamp and is not an official live scorecard; XI remains unconfirmed.")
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
    extracted = extract_rendered_board_xi(page, expected)
    if not extracted:
        print("Official page contains no unambiguous rendered team-panel XI of exactly 11 players per side; XI remains unconfirmed.")
        return 0

    try:
        from scripts.player_name_aliases import canonical_player_name
    except ImportError:
        from player_name_aliases import canonical_player_name
    roster_lookup = {}
    for roster_team in data.get("teams") or []:
        roster_name = str(roster_team.get("name") or "")
        roster_lookup[roster_name] = {}
        for player in roster_team.get("players") or []:
            roster_player_name = str(player.get("name") or "").strip()
            canonical = canonical_player_name(roster_player_name)
            if canonical:
                roster_lookup[roster_name].setdefault(canonical, []).append(roster_player_name)

    confirmed = {}
    for team in expected:
        resolved = []
        for page_name in extracted[team]:
            canonical = canonical_player_name(page_name)
            candidates = roster_lookup.get(team, {}).get(canonical, [])
            if len(candidates) != 1:
                print("Rendered board XI player did not uniquely match the published squad for " + team + ": " + page_name)
                return 0
            resolved.append(candidates[0])
        if len(resolved) != 11 or len({canonical_player_name(name) for name in resolved}) != 11:
            print("Rendered board XI failed exact roster uniqueness for " + team + "; XI remains unconfirmed.")
            return 0
        supplied = [str(name).strip() for name in teams.get(team) or [] if str(name).strip()]
        if supplied and {canonical_player_name(name) for name in supplied} != {canonical_player_name(name) for name in resolved}:
            print("Configured XI candidate disagrees with rendered board XI for " + team + "; XI remains unconfirmed.")
            return 0
        confirmed[team] = resolved

    final_xi = {
        "status": "confirmed",
        "target_match_key": key,
        "source": final_url,
        "source_type": source_type or "official_live_scorecard",
        "announced_at": announced_at,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "teams": confirmed,
        "verification_method": "Exact fixture verified on an official live scorecard; explicit Playing XI section, exactly 11 names per side, roster-canonical matching and optional candidate cross-check.",
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }
    if not store_if_valid_official_xi(data, final_xi):
        data["official_playing_xi_candidate"] = final_xi
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Rendered official-board XI rejected by shared readiness validator; retaining candidate only.")
        return 0
    print("Official ICC/board page matched all 22 names and passed shared provenance validation.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
