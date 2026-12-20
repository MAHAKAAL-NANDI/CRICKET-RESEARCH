#!/usr/bin/env python3
"""Collect published match squads from Cricket Australia's official match preview.

Squads are never promoted to an official playing XI. The preview must identify
both exact target teams and contain a Match squads section for that fixture.
"""
import html
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
UA = "Mozilla/5.0 (compatible; CricketResearch/1.0)"

class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, value):
        if value and value.strip():
            self.parts.append(value.strip())
    def text(self):
        return " ".join(self.parts)

class _PlayerImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.names = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag.casefold() == "div" and "player-card" in str(attrs.get("class") or "").split():
            name = str(attrs.get("data-name") or "").strip()
            if name and re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,55}", name):
                self.names.append(name.title())
        if tag.casefold() == "span" and "player-card-name" in str(attrs.get("class") or "").split():
            name = str(attrs.get("title") or "").strip()
            if name and re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,55}", name):
                self.names.append(name.title())
        if tag.casefold() == "img":
            src = str(attrs.get("src") or "")
            name = re.sub(r"\s+", " ", str(attrs.get("alt") or "")).strip()
            if name and ("/uploads/" in src or "cloudfront.net/ILT20/feeds/PlayerImage/" in src):
                if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,55}", name):
                    self.names.append(name.title())

def _fetch_ilt20_roster(url):
    if not url.startswith("https://www.ilt20.ae/team/"):
        raise RuntimeError("ILT20 roster URL is outside the official team domain.")
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.ilt20.ae/",
        "Connection": "keep-alive",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        final_url = response.geturl()
        body = response.read().decode("utf-8", "replace")
    if not final_url.startswith("https://www.ilt20.ae/team/"):
        raise RuntimeError("ILT20 roster page redirected outside the official team domain.")
    parser = _PlayerImages()
    parser.feed(body)
    names = list(dict.fromkeys(parser.names))
    if not 11 <= len(names) <= 30:
        raise RuntimeError("Official ILT20 team roster did not contain 11–30 distinct player image names.")
    return names, final_url

ILT20_TEAM_LABELS = (
    "Abu Dhabi Knight Riders", "Desert Vipers", "Dubai Capitals",
    "Gulf Giants", "MI Emirates", "Sharjah Warriorz",
)

def _fetch_ilt20_squad_article(url):
    if not url.startswith("https://www.ilt20.ae/news/"):
        raise RuntimeError("ILT20 full-squad article URL is outside the official news domain.")
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=30) as response:
        final_url = response.geturl()
        body = response.read().decode("utf-8", "replace")
    if not final_url.startswith("https://www.ilt20.ae/news/"):
        raise RuntimeError("ILT20 squad article redirected outside the official news domain.")
    plain = _plain(body)
    if "DP World ILT20 Season 5 Full Squads" not in plain:
        raise RuntimeError("Official ILT20 article does not contain the Season 5 full-squads section.")
    return body, final_url

def _parse_ilt20_squad_article(article_html, team_name):
    plain = _plain(article_html)
    marker = "DP World ILT20 Season 5 Full Squads"
    start = plain.casefold().find(marker.casefold())
    if start < 0:
        return []
    section = plain[start + len(marker):]
    team_pattern = re.compile(r"(?:^|\s+)" + re.escape(team_name) + r"\s*:\s*", flags=re.I)
    match = team_pattern.search(section)
    if not match:
        return []
    body = section[match.end():]
    next_positions = []
    for label in ILT20_TEAM_LABELS:
        if label.casefold() == team_name.casefold():
            continue
        next_match = re.search(r"\s+" + re.escape(label) + r"\s*:", body, flags=re.I)
        if next_match:
            next_positions.append(next_match.start())
    if next_positions:
        body = body[:min(next_positions)]
    names = []
    for raw in body.split(","):
        name = re.sub(r"\s*\([^)]*\)\s*$", "", raw).replace("†", "").strip()
        if name:
            names.append(" ".join(name.split()))
    keys = [_player_key(name) for name in names]
    if not 11 <= len(names) <= 30 or len(set(keys)) != len(keys):
        return []
    return names

def _fetch(url):
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.cricket.com.au/",
        "Connection": "keep-alive",
    }
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            final_url = response.geturl()
            body = response.read().decode("utf-8", "replace")
    except Exception as exc:
        raise RuntimeError("Unable to fetch official page " + url + ": " + str(exc)) from exc
    if not final_url.startswith("https://www.cricket.com.au/"):
        raise RuntimeError("Cricket Australia page redirected outside its official domain.")
    return body, final_url

def _plain(fragment):
    parser = _Text()
    parser.feed(fragment)
    return re.sub(r"\s+", " ", html.unescape(parser.text())).strip()

def _parse_team_squad(article_html, team_name):
    blocks = re.findall(r"<blockquote\b[^>]*>(.*?)</blockquote>", article_html, flags=re.I | re.S)
    found = []
    for block in blocks:
        value = _plain(block)
        match = re.search(r"^" + re.escape(team_name) + r"\s*:\s*(.*)$", value, flags=re.I)
        if not match:
            continue
        names_text = re.split(r"\b(?:Unchanged|Ins\s*:|Outs\s*:)", match.group(1), maxsplit=1, flags=re.I)[0]
        names = []
        for raw in names_text.split(","):
            name = re.sub(r"\s*\([^)]*\)\s*$", "", raw).replace("†", "").strip()
            if name:
                names.append(" ".join(name.split()))
        keys = [re.sub(r"[^a-z0-9]", "", name.casefold()) for name in names]
        if 11 <= len(names) <= 30 and len(set(keys)) == len(keys):
            found.append(names)
    return found[0] if len(found) == 1 else []

def _source_label(team_name):
    return re.sub(r"\s+(?:Men|Women)$", "", str(team_name or ""), flags=re.I).strip()

def _player_key(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())

def merge_squad_players(previous_team, published_names, source):
    """Keep researched player records when the same player remains in the squad."""
    previous = {}
    for player in (previous_team or {}).get("players", []):
        key = _player_key(player.get("name"))
        if key:
            previous[key] = player
    merged = []
    for name in published_names:
        old = previous.get(_player_key(name), {})
        record = dict(old)
        record["name"] = name
        record["role"] = old.get("role") or "Unspecified"
        record["recent_matches"] = list(old.get("recent_matches") or [])
        record["history_required_records"] = old.get("history_required_records", 10)
        record["squad_source"] = source
        merged.append(record)
    return merged

def official_xi_for_fixture(data, fixture_key, team_names):
    """Return XI only when both exact-fixture teams have separately verified 11s."""
    xi = data.get("official_playing_xi") or {}
    if xi.get("status") != "confirmed" or xi.get("target_match_key") != fixture_key:
        return None
    source_teams = xi.get("teams") or {}
    selected = {}
    for team_name in team_names:
        names = source_teams.get(team_name)
        if not isinstance(names, list):
            return None
        clean = [str(name).strip() for name in names if str(name).strip()]
        if len(clean) != 11 or len({_player_key(name) for name in clean}) != 11:
            return None
        selected[team_name] = clean
    return selected

def _find_official_preview(match_url, team_a, team_b):
    if not match_url.startswith("https://www.cricket.com.au/matches/CA:"):
        raise RuntimeError("Target fixture has no official Cricket Australia match-centre URL.")
    label_a, label_b = _source_label(team_a), _source_label(team_b)
    match_html, _ = _fetch(match_url)
    hrefs = re.findall(r"""href=["']([^"']*/news/\d+[^"']*)["']""", match_html, flags=re.I)
    urls = []
    for href in hrefs:
        url = html.unescape(href)
        if url.startswith("/"):
            url = "https://www.cricket.com.au" + url
        elif url.startswith("//"):
            url = "https:" + url
        if url.startswith("https://www.cricket.com.au/news/") and url not in urls:
            urls.append(url.split("?")[0])
    candidates = []
    for url in urls[:30]:
        try:
            article, final_url = _fetch(url)
        except Exception:
            continue
        text = _plain(article)
        if not re.search(r"Match squads", text, flags=re.I):
            continue
        who = re.search(r"Who\s*:\s*(.+?)(?:\s+What\s*:|\s+Where\s*:|$)", text, flags=re.I)
        if not who:
            continue
        fixture_line = who.group(1).casefold()
        pair_ok = (
            label_a.casefold() in fixture_line and label_b.casefold() in fixture_line
        ) or (
            label_b.casefold() in fixture_line and label_a.casefold() in fixture_line
        )
        if not pair_ok:
            continue
        squad_a = _parse_team_squad(article, label_a)
        squad_b = _parse_team_squad(article, label_b)
        if squad_a and squad_b:
            candidates.append((final_url, squad_a, squad_b))
    if len(candidates) != 1:
        raise RuntimeError("No unique official Cricket Australia match preview with both squads was found.")
    return candidates[0]

def _dedupe_squad_names(values):
    result, seen = [], set()
    for value in values if isinstance(values, list) else []:
        if isinstance(value, dict):
            value = value.get("name") or value.get("fullName") or ""
        if not isinstance(value, str):
            continue
        name = " ".join(value.split())
        key = re.sub(r"[^a-z0-9]", "", name.casefold())
        if name and key and key not in seen:
            result.append(name)
            seen.add(key)
    return result

def main():
    raw_state = DATA.read_text(encoding="utf-8")
    try:
        data = json.loads(raw_state)
    except json.JSONDecodeError as exc:
        lines = raw_state.splitlines()
        context = " | ".join(lines[max(0, exc.lineno - 2):exc.lineno + 1])
        print("Research state JSON invalid at " + str(DATA) + f" line {exc.lineno}, column {exc.colno}, char {exc.pos}: " + repr(context[:1200]), file=sys.stderr)
        raise
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or "").strip(), str(match.get("team_2") or "").strip()]
    fixture_key = "|".join(expected + [str(match.get("date") or "")])
    try:
        if not all(expected) or expected[0].casefold() == expected[1].casefold():
            raise RuntimeError("Target fixture team identity is incomplete.")
        if match.get("ilt20_squad_source_url"):
            article, source = _fetch_ilt20_squad_article(str(match["ilt20_squad_source_url"]))
            players_a = _parse_ilt20_squad_article(article, expected[0])
            players_b = _parse_ilt20_squad_article(article, expected[1])
            if not players_a or not players_b:
                raise RuntimeError("Official ILT20 Season 5 full-squads article did not yield both exact team lists.")
            source_a = source_b = source
            source_name = "Official DP World ILT20 Season 5 full-squads article"
        elif match.get("ilt20_roster_urls") and match.get("ilt20_rosters"):
            roster_urls = match.get("ilt20_roster_urls") or []
            if len(roster_urls) != 2:
                raise RuntimeError("Both official ILT20 team roster URLs are required.")
            roster_map = match.get("ilt20_rosters") or {}
            players_a = _dedupe_squad_names(roster_map.get(expected[0]))
            players_b = _dedupe_squad_names(roster_map.get(expected[1]))
            if not (11 <= len(players_a) <= 30 and 11 <= len(players_b) <= 30):
                raise RuntimeError("Official ILT20 roster snapshot is incomplete or has invalid player counts.")
            source_a, source_b = str(roster_urls[0]), str(roster_urls[1])
            source = "https://www.ilt20.ae/"
            source_name = "Official DP World ILT20 season roster pages"
        elif match.get("ilt20_roster_urls"):
            roster_urls = match.get("ilt20_roster_urls") or []
            if len(roster_urls) != 2:
                raise RuntimeError("Both official ILT20 team roster URLs are required.")
            players_a, source_a = _fetch_ilt20_roster(str(roster_urls[0]))
            players_b, source_b = _fetch_ilt20_roster(str(roster_urls[1]))
            source = "https://www.ilt20.ae/"
            source_name = "Official DP World ILT20 team roster pages"
        else:
            match_url = str(match.get("cricket_australia_match_url") or "")
            source, players_a, players_b = _find_official_preview(match_url, expected[0], expected[1])
            source_a = source_b = source
            source_name = "Cricket Australia official match preview"
        previous_teams = {
            str(team.get("name") or "").casefold(): team
            for team in data.get("teams", []) if isinstance(team, dict)
        }
        published = {expected[0]: players_a, expected[1]: players_b}
        active_xi = official_xi_for_fixture(data, fixture_key, expected)
        teams = []
        for name in expected:
            active_names = active_xi[name] if active_xi else published[name]
            previous_team = previous_teams.get(name.casefold())
            teams.append({
                "name": name,
                "players": merge_squad_players(previous_team, active_names, source),
                "squad_source": source_a if name == expected[0] else source_b,
                "squad_checked_at": datetime.now(timezone.utc).isoformat(),
            })
        data["teams"] = teams
        data["published_squads"] = {
            "fixture_key": fixture_key,
            "source": source,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "teams": published,
        }
        data["squad_source"] = {
            "source": source,
            "source_name": source_name,
            "status": "published_squad",
            "fixture_key": fixture_key,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "note": (
                "Official season roster pages only; not a match-specific squad announcement or playing XI."
                if "season roster" in source_name.casefold() else
                "First-party published match squad retained separately; not an official playing XI."
            ),
        }
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(("Stored official ILT20 season rosters for " if "season roster" in source_name.casefold()
               else "Stored official published match squads for ") + expected[0] + " and " + expected[1] + ".")
        print("Source: " + source)
        print("Squad sizes: " + str(len(players_a)) + " and " + str(len(players_b)) + "; not official XI.")
        return 0
    except Exception as exc:
        prior_squad = data.get("squad_source") or {}
        same_fixture_squad = (
            prior_squad.get("fixture_key") == fixture_key
            and prior_squad.get("status") in ("published_match_squads", "published_squad")
            and bool(data.get("teams"))
        )
        prior_xi = official_xi_for_fixture(data, fixture_key, expected)
        if not same_fixture_squad and not prior_xi:
            data["teams"] = []
            data.pop("published_squads", None)
            if (data.get("official_playing_xi") or {}).get("target_match_key") != fixture_key:
                data.pop("official_playing_xi", None)
            data["squad_source"] = {
                "status": "unavailable_for_target_fixture",
                "fixture_key": fixture_key,
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "note": "No exact-fixture first-party match-squad source was verified: " + str(exc)[:300],
            }
            print("No verified published squad dataset for target fixture; cleared stale roster: " + str(exc))
        else:
            prior_squad["last_check_error"] = str(exc)[:300]
            prior_squad["last_checked_at"] = datetime.now(timezone.utc).isoformat()
            data["squad_source"] = prior_squad
            print("Squad source temporarily unavailable; retained the verified exact-fixture roster and player histories.")
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("Squad collection failed safely: " + str(exc), file=sys.stderr)
        sys.exit(1)


# ---------------------------------------------------------------------------
# Fixture-scoped reusable collector API. The production CLI above remains
# deliberately fail-closed until a real provider fetcher is configured.
# ---------------------------------------------------------------------------
import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse


@dataclass(frozen=True)
class FixtureSpec:
    competition: str
    team_a: str
    team_b: str
    date: str
    fixture_id: str = ""

    def normalized_id(self):
        raw = self.fixture_id or "|".join(
            (self.competition, self.team_a, self.team_b, self.date)
        )
        slug = re.sub(r"[^a-z0-9]+", "-", raw.casefold()).strip("-")[:72]
        if not slug:
            raise ValueError("Fixture identity is empty.")
        # Hash suffix prevents two distinct fixture keys collapsing to one slug.
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
        return f"{slug}-{digest}"


@dataclass
class SquadPayload:
    fixture_id: str
    teams: dict
    status: str
    source_url: str = ""
    source_name: str = ""
    fetched_at_utc: str = ""
    xi_announced_at_utc: str = ""
    toss_time_utc: str = ""
    payload_sha256: str = ""


# Only recognized cricket-board, competition, or team-controlled domains.
_SQUAD_SOURCE_HOSTS = (
    "bcci.tv", "iplt20.com", "cricket.com.au", "icc-cricket.com",
    "ecb.co.uk", "pcb.com.pk", "srilankacricket.lk", "nzcricket.co.nz",
    "cricketireland.ie", "windiescricket.com", "ilt20.ae",
    "perthscorchers.com.au", "hobarthurricanes.com.au",
    "sydneythunder.com.au", "sydneysixers.com.au",
    "melbournerenegades.com.au", "melbournestars.com.au",
    "brisbaneheat.com.au", "adelaidestrikers.com.au",
    "thunder.nsw.cricket.com.au", "cricket.co.za",
    "bcci.tv", "cricbuzz.com",
)


def _trusted_squad_url(value):
    try:
        parsed = urlparse(str(value or "").strip())
        host = (parsed.hostname or "").casefold().rstrip(".")
        return (
            parsed.scheme == "https"
            and not parsed.username and not parsed.password
            and any(host == allowed or host.endswith("." + allowed)
                    for allowed in _SQUAD_SOURCE_HOSTS)
        )
    except ValueError:
        return False


def _dedupe_squad_names(values):
    result, seen = [], set()
    for value in values if isinstance(values, list) else []:
        if isinstance(value, dict):
            value = value.get("name") or value.get("fullName") or ""
        if not isinstance(value, str):
            continue
        name = " ".join(value.split())
        key = re.sub(r"[^a-z0-9]", "", name.casefold())
        if name and key and key not in seen:
            result.append(name)
            seen.add(key)
    return result


class _SquadAdapter:
    def __init__(self, fetcher=None):
        self.fetcher = fetcher

    def fetch(self, fixture):
        if self.fetcher is None:
            return None
        result = self.fetcher(fixture)
        return result if isinstance(result, dict) else None


class CricbuzzSquadAdapter(_SquadAdapter):
    """Cricbuzz can provide a squad preview, but is not an approved XI authority."""
    source_name = "Cricbuzz"

    def collect(self, fixture):
        raw = self.fetch(fixture)
        if not raw:
            return None
        return _normalize_adapter_payload(fixture, raw, self.source_name,
                                          allow_xi=False)


class BoardOrLeagueFallbackAdapter(_SquadAdapter):
    """First-party board/league fallback; never infers XI from squad membership."""
    source_name = "Board/League first-party source"

    def collect(self, fixture):
        raw = self.fetch(fixture)
        if not raw:
            return None
        return _normalize_adapter_payload(fixture, raw, self.source_name,
                                          allow_xi=True)


def _normalize_adapter_payload(fixture, raw, source_name, allow_xi):
    source = str(raw.get("source_url") or "").strip()
    if not _trusted_squad_url(source):
        return None
    team_a = _dedupe_squad_names(raw.get("team_a_players"))
    team_b = _dedupe_squad_names(raw.get("team_b_players"))
    if len(team_a) < 11 or len(team_a) > 30 or len(team_b) < 11 or len(team_b) > 30:
        return None

    status = "FULL_SQUAD"
    announced = ""
    # XI must be an explicit, separately identified list of exactly 11 per team.
    # Never truncate a published squad to manufacture an XI.
    if allow_xi and raw.get("is_official_xi") is True:
        xi_a = _dedupe_squad_names(raw.get("official_xi_team_a_players"))
        xi_b = _dedupe_squad_names(raw.get("official_xi_team_b_players"))
        stamp = str(raw.get("xi_announced_at_utc") or "").strip()
        try:
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            valid_stamp = parsed.tzinfo is not None and parsed.utcoffset() is not None
            valid_stamp = valid_stamp and parsed.astimezone(timezone.utc) <= datetime.now(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            valid_stamp = False
        if len(xi_a) == 11 and len(xi_b) == 11 and valid_stamp:
            status = "CONFIRMED_XI"
            team_a, team_b = xi_a, xi_b
            announced = parsed.astimezone(timezone.utc).isoformat()

    payload = {
        "fixture_id": fixture.normalized_id(),
        "competition": fixture.competition,
        "date": fixture.date,
        "teams": {fixture.team_a: team_a, fixture.team_b: team_b},
        "status": status,
        "source_url": source,
        "source_name": source_name,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "xi_announced_at_utc": announced or None,
        "toss_time_utc": raw.get("toss_time_utc"),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False,
                   separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return SquadPayload(
        fixture_id=payload["fixture_id"], teams=payload["teams"],
        status=status, source_url=source, source_name=source_name,
        fetched_at_utc=payload["fetched_at_utc"],
        xi_announced_at_utc=announced or None, toss_time_utc=str(raw.get("toss_time_utc") or ""),
        payload_sha256=digest,
    )


def collect_fixture_squads(fixture, adapters, root):
    """Collect only this fixture's data and atomically persist its provenance."""
    fixture_id = fixture.normalized_id()
    selected = None
    for adapter in adapters:
        try:
            candidate = adapter.collect(fixture)
        except Exception:
            candidate = None
        if candidate and candidate.fixture_id == fixture_id:
            # A verified XI takes precedence; otherwise retain the first valid full squad.
            if candidate.status == "CONFIRMED_XI":
                selected = candidate
                break
            if selected is None:
                selected = candidate
    if selected is None:
        selected = SquadPayload(
            fixture_id=fixture_id,
            teams={fixture.team_a: [], fixture.team_b: []},
            status="UNAVAILABLE",
        )
        body = {
            "fixture_id": fixture_id, "teams": selected.teams,
            "status": selected.status, "source_url": None,
            "source_name": None, "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
            "xi_announced_at_utc": None, "toss_time_utc": None,
        }
        selected.payload_sha256 = hashlib.sha256(
            json.dumps(body, sort_keys=True).encode("utf-8")
        ).hexdigest()

    destination = Path(root) / "fixtures" / fixture_id / "squads.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "fixture_id": selected.fixture_id,
        "competition": fixture.competition,
        "date": fixture.date,
        "teams": selected.teams,
        "status": selected.status,
        "source_url": selected.source_url or None,
        "source_name": selected.source_name or None,
        "fetched_at_utc": selected.fetched_at_utc or datetime.now(timezone.utc).isoformat(),
        "xi_announced_at_utc": selected.xi_announced_at_utc or None,
        "toss_time_utc": selected.toss_time_utc or None,
        "payload_sha256": selected.payload_sha256,
    }
    fd, temporary = tempfile.mkstemp(prefix=".squads-", dir=str(destination.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(body, stream, indent=2, ensure_ascii=False, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return selected
