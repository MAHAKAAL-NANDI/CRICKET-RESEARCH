"""Fixture-bound extraction of BCCI Playing XI from its official scorecard JSON API."""
import json
import re
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse, urljoin


def _norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def fetch_json(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status))
        return json.loads(response.read().decode("utf-8", "replace")), response.geturl()


def _scorecard_gid(source_url, fetcher):
    parsed = urlparse(source_url)
    if parsed.scheme != "https" or (parsed.hostname or "").casefold() not in {"bcci.tv", "www.bcci.tv"}:
        return ""
    match = re.search(r"/matches/([0-9a-f-]{36})(?:/|$)", parsed.path, re.I)
    if match:
        return match.group(1)
    # Resolve older numeric match routes to BCCI's canonical UUID route.
    try:
        request = urllib.request.Request(source_url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
            "Accept": "text/html,application/xhtml+xml",
        })
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                return ""
            final_url = response.geturl()
            html = response.read().decode("utf-8", "replace")
    except Exception:
        return ""

    # BCCI numeric match routes may not HTTP-redirect; the rendered page exposes
    # its canonical UUID route in rel=canonical / og:url instead.
    candidates = [final_url]
    for tag in re.findall(r"<link\b[^>]*>", html, re.I):
        attrs = dict((key.casefold(), value) for key, value in re.findall(
            r"""([a-zA-Z_:][-a-zA-Z0-9_:]*)\s*=\s*["']([^"']*)["']""", tag
        ))
        if "canonical" in str(attrs.get("rel", "")).casefold().split() and attrs.get("href"):
            candidates.append(attrs["href"])
    for tag in re.findall(r"<meta\b[^>]*>", html, re.I):
        attrs = dict((key.casefold(), value) for key, value in re.findall(
            r"""([a-zA-Z_:][-a-zA-Z0-9_:]*)\s*=\s*["']([^"']*)["']""", tag
        ))
        if str(attrs.get("property", "")).casefold() == "og:url" and attrs.get("content"):
            candidates.append(attrs["content"])

    for candidate in candidates:
        final = urlparse(urljoin(final_url, candidate))
        if (final.scheme != "https" or (final.hostname or "").casefold() not in {"bcci.tv", "www.bcci.tv"}):
            continue
        match = re.search(r"/matches/([0-9a-f-]{36})(?:/|$)", final.path, re.I)
        if match:
            return match.group(1)
    return ""


def parse_scorecard_xi(payload, match):
    """Accept XI only when official scorecard lists exactly 11 unique participants per side."""
    data = payload.get("data") if isinstance(payload, dict) else None
    header = data.get("matchCentreHeader") if isinstance(data, dict) else None
    if not isinstance(header, dict):
        return None
    target_date = str(match.get("date") or "")
    start = str(header.get("startDateTimeUtc") or "")
    try:
        start_stamp = datetime.fromisoformat(start.replace("Z", "+00:00"))
        if start_stamp.tzinfo is None or start_stamp.utcoffset() is None:
            return None
        # Fixture dates are normally expressed in the venue's local calendar day.
        # Honor an explicit IANA timezone first; otherwise map common timezone
        # abbreviations from the configured match time (not the UTC date).
        from zoneinfo import ZoneInfo
        venue_timezone = str(match.get("timezone") or "").strip()
        if not venue_timezone:
            time_text = str(match.get("time") or "")
            timezone_abbreviation = re.search(r"\\b(IST|UTC|GMT|AEST|AEDT|BST|CET|CEST)\\b", time_text, re.I)
            timezone_map = {
                "IST": "Asia/Kolkata", "UTC": "UTC", "GMT": "Etc/GMT",
                "AEST": "Australia/Brisbane", "AEDT": "Australia/Sydney",
                "BST": "Europe/London", "CET": "Europe/Paris", "CEST": "Europe/Paris",
            }
            venue_timezone = timezone_map.get(timezone_abbreviation.group(1).upper(), "UTC") if timezone_abbreviation else "UTC"
        actual_date = start_stamp.astimezone(ZoneInfo(venue_timezone)).date().isoformat()
    except (ValueError, TypeError, KeyError):
        actual_date = ""
    if actual_date != target_date:
        return None
    teams_meta = header.get("teams") or []
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    team_ids = {}
    for expected_team in expected:
        hits = [t for t in teams_meta if _norm(t.get("name")) == _norm(expected_team)]
        if len(hits) != 1 or not hits[0].get("id"):
            return None
        team_ids[expected_team] = str(hits[0]["id"])
    innings = data.get("innings") or []
    confirmed = {}
    for team_name, team_id in team_ids.items():
        team_innings = [item for item in innings if str(item.get("teamId") or "") == team_id]
        if not team_innings:
            return None
        # Usually one innings per team; gather participant rows without counting repeated bowling rows.
        players = {}
        for inning in team_innings:
            for field in ("battingRows", "didNotBat"):
                for player in inning.get(field) or []:
                    player_id = str(player.get("playerId") or "").strip()
                    name = str(player.get("playerName") or "").strip()
                    if not player_id or not name:
                        return None
                    if player_id in players and _norm(players[player_id]) != _norm(name):
                        return None
                    players[player_id] = name
        if len(players) != 11 or len({_norm(name) for name in players.values()}) != 11:
            return None
        confirmed[team_name] = list(players.values())
    # Ensure scorecard's official team labels include both target teams, not a misbound fixture.
    title = str(header.get("title") or "")
    if not all(re.search(r"(?<![a-z0-9])" + re.escape(team) + r"(?![a-z0-9])", title, re.I) for team in expected):
        return None
    observed = str(data.get("generatedAt") or "")
    try:
        stamp = datetime.fromisoformat(observed.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            return None
    except (ValueError, TypeError):
        return None
    return {
        "status": "confirmed",
        "target_match_key": "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date")),
        "source": "https://www.bcci.tv/api/bff/feed/v1/matches/" + str(header.get("gid") or "") + "/scorecard",
        "source_type": "official_live_scorecard",
        "announced_at": None,
        "observed_at": stamp.astimezone(timezone.utc).isoformat(),
        "teams": confirmed,
        "verification_method": "Fixture-bound official BCCI scorecard JSON API: fixture date and team labels matched; batting and did-not-bat lists combined to exactly 11 unique player IDs/names per side.",
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }


def discover_official_xi(match, data, fetcher=fetch_json):
    source = str(match.get("bcci_match_url") or match.get("board_scorecard_url") or "").strip()
    if not source:
        return None
    gid = _scorecard_gid(source, fetcher)
    if not gid:
        return None
    api_url = "https://www.bcci.tv/api/bff/feed/v1/matches/" + gid + "/scorecard"
    try:
        payload, final_url = fetcher(api_url)
    except Exception:
        return None
    parsed = urlparse(final_url)
    if parsed.scheme != "https" or (parsed.hostname or "").casefold() not in {"bcci.tv", "www.bcci.tv"}:
        return None
    result = parse_scorecard_xi(payload, match)
    if not result or result["source"] != api_url:
        return None
    # Cross-check all 22 names against the published full squads, where those rosters are available.
    try:
        from scripts.player_name_aliases import canonical_player_name
    except ImportError:
        from player_name_aliases import canonical_player_name
    squad_lookup = {}
    for team in data.get("teams") or []:
        roster_name = str(team.get("name") or "")
        squad_lookup[roster_name] = {}
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            canonical = canonical_player_name(name)
            if canonical:
                squad_lookup[roster_name].setdefault(canonical, []).append(name)
    expected = (str(match.get("team_1") or ""), str(match.get("team_2") or ""))
    resolved = {}
    for team_name in expected:
        roster = squad_lookup.get(team_name)
        if not roster:
            return None
        output = []
        for page_name in result["teams"][team_name]:
            candidates = roster.get(canonical_player_name(page_name), [])
            if len(candidates) != 1:
                return None
            output.append(candidates[0])
        if len(output) != 11 or len({canonical_player_name(name) for name in output}) != 11:
            return None
        resolved[team_name] = output
    result["teams"] = resolved
    return result
