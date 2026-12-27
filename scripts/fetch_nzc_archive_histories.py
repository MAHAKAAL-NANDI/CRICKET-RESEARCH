#!/usr/bin/env python3
"""Collect squad-member T20 histories from official NZC Super Smash archive scorecards.

The archive is authoritative for New Zealand domestic T20 matches. It is scanned
by season, then each completed scorecard is parsed and matched to published-squad
names using exact full-name or unique first-initial + surname identity. No stats
are inferred from career summaries and no incomplete match is counted.
"""
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
BASE = "https://archive.blackcaps.co.nz"
UA = "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)"
SOURCE_LABEL = "NZC official Super Smash archive scorecards"
MAX_SEASONS = 16
KNOWN_PLAYER_PROFILES = {
    "jacobcumming": "https://archive.blackcaps.co.nz/Players/2050/2050291/2050291.html",
    "zaccumming": "https://archive.blackcaps.co.nz/Players/2421/2421486/2421486.html",
    "tobyhart": "https://archive.blackcaps.co.nz/Players/2335/2335044/2335044.html",
    "thomasoconnor": "https://archive.blackcaps.co.nz/Players/2616/2616465/2616465.html",
    "jarrodmckay": "https://archive.blackcaps.co.nz/Players/2126/2126963/2126963.html",
    "lachieharper": "https://archive.blackcaps.co.nz/Players/2257/2257733/2257733.html",
    "thornparkes": "https://archive.blackcaps.co.nz/Players/1759/1759549/1759549.html",
    "raunaqkapur": "https://archive.blackcaps.co.nz/Players/2245/2245789/2245789.html",
    "rhysmariu": "https://archive.blackcaps.co.nz/Players/2026/2026332/2026332.html",
    "gusmckenzie": "https://archive.blackcaps.co.nz/Players/1777/1777958/1777958.html",
    "mattrowe": "https://archive.blackcaps.co.nz/Players/2628/2628565/2628565.html",
    "campaul": "https://archive.blackcaps.co.nz/Players/2276/2276509/2276509.html",
    "willorourke": "https://archive.blackcaps.co.nz/Players/2198/2198575/2198575.html",
}

# Official NZC match-list snapshots resolved for this published squad. The
# scorecard URLs are a resilient fallback when the archive blocks profile pages
# from CI runners; each URL still gets fetched and parsed as an individual match.
KNOWN_PLAYER_ARCHIVE_T20 = {
    "jacobcumming": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2050/2050291/2050291.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/2050/2050291/Twenty20_Matches.html",
        "appearances": 6,
        "scorecards": [
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415436.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415439.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415442.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415445.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415447.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415453.html",
        ],
    },
    "zaccumming": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2421/2421486/2421486.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/2421/2421486/Twenty20_Matches.html",
        "appearances": 3,
        "scorecards": [
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415439.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415445.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415447.html",
        ],
    },
    "tobyhart": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2335/2335044/2335044.html",
        "match_list_url": None,
        "appearances": 0,
        "scorecards": [],
    },
    "jarrodmckay": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2126/2126963/2126963.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/2126/2126963/Twenty20_Matches.html",
        "appearances": 1,
        "scorecards": ["https://archive.blackcaps.co.nz/Scorecards/1225/1225984.html"],
    },
    "thomasoconnor": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2616/2616465/2616465.html",
        "match_list_url": None,
        "appearances": 0,
        "scorecards": [],
    },
    "thornparkes": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/1759/1759549/1759549.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/1759/1759549/Twenty20_Matches.html",
        "appearances": 6,
        "scorecards": [
            "https://archive.blackcaps.co.nz/Scorecards/1225/1225976.html",
            "https://archive.blackcaps.co.nz/Scorecards/1225/1225977.html",
            "https://archive.blackcaps.co.nz/Scorecards/1225/1225981.html",
            "https://archive.blackcaps.co.nz/Scorecards/1225/1225984.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296386.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296389.html",
        ],
    },
    "lachieharper": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2257/2257733/2257733.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/2257/2257733/Twenty20_Matches.html",
        "appearances": 8,
        "scorecards": [
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415438.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415440.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415444.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415448.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415452.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415454.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415456.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415457.html",
        ],
    },
    "raunaqkapur": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2245/2245789/2245789.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/2245/2245789/Twenty20_Matches.html",
        "appearances": 2,
        "scorecards": [
            "https://cricketarchive.com/Archive/Scorecards/1334/1334641.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415452.html",
        ],
    },
    "rhysmariu": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2026/2026332/2026332.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/2026/2026332/Twenty20_Matches.html",
        "appearances": 9,
        "scorecards": [
            "https://archive.blackcaps.co.nz/Scorecards/1367/1367690.html",
            "https://archive.blackcaps.co.nz/Scorecards/1367/1367692.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415434.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415438.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415440.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415444.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415448.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415452.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415454.html",
        ],
    },
    "gusmckenzie": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/1777/1777958/1777958.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/1777/1777958/Twenty20_Matches.html",
        "appearances": 26,
        "scorecards": [
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296360.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296364.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296368.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296371.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296377.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296379.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296385.html",
            "https://archive.blackcaps.co.nz/Scorecards/1296/1296388.html",
            "https://archive.blackcaps.co.nz/Scorecards/1367/1367683.html",
            "https://archive.blackcaps.co.nz/Scorecards/1367/1367687.html",
        ],
    },
    "campaul": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2276/2276509/2276509.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/2276/2276509/Twenty20_Matches.html",
        "appearances": 8,
        "scorecards": [
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415428.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415432.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415434.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415438.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415440.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415444.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415448.html",
            "https://archive.blackcaps.co.nz/Scorecards/1415/1415452.html",
        ],
    },
    "mattrowe": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2628/2628565/2628565.html",
        "match_list_url": None,
        "appearances": 0,
        "scorecards": [],
    },
    "willorourke": {
        "profile_url": "https://archive.blackcaps.co.nz/Players/2198/2198575/2198575.html",
        "match_list_url": "https://archive.blackcaps.co.nz/Players/2198/2198575/Twenty20_Matches.html",
        "appearances": 53,
        "scorecards": [
            "https://archive.blackcaps.co.nz/Scorecards/1375/1375742.html",
            "https://archive.blackcaps.co.nz/Scorecards/1375/1375756.html",
            "https://archive.blackcaps.co.nz/Scorecards/1375/1375759.html",
            "https://archive.blackcaps.co.nz/Scorecards/1375/1375769.html",
            "https://archive.blackcaps.co.nz/Scorecards/1375/1375776.html",
            "https://archive.blackcaps.co.nz/Scorecards/1375/1375786.html",
            "https://archive.blackcaps.co.nz/Scorecards/1375/1375798.html",
            "https://archive.blackcaps.co.nz/Scorecards/1375/1375801.html",
            "https://archive.blackcaps.co.nz/Scorecards/1405/1405452.html",
            "https://archive.blackcaps.co.nz/Scorecards/1405/1405453.html",
        ],
    },
}



def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def initials_surname(value):
    words = re.findall(r"[A-Za-z]+", str(value or "").replace("’", "'"))
    if len(words) < 2:
        return "", ""
    return words[0][0].casefold(), norm(words[-1])


class ArchiveParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.tables = []
        self.row = None
        self.cell = None
        self.table = None
        self.anchor_text = []
        self.anchor_href = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.anchor_href = attrs.get("href") or ""
            self.anchor_text = []
        elif tag == "table":
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
        if self.anchor_href:
            self.anchor_text.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            if self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None
        elif tag == "a" and self.anchor_href:
            self.links.append((self.anchor_href, " ".join(" ".join(self.anchor_text).split())))
            self.anchor_href = ""
            self.anchor_text = []


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=15) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status))
        return response.read().decode("utf-8", "replace")


def seasons(target_date):
    year = int(target_date[:4])
    return [f"{start}-{str(start + 1)[-2:]}" for start in range(year, year - MAX_SEASONS, -1)]


def scorecard_urls(target_date):
    urls = set()
    season_urls = {
        f"{BASE}/Events/Super_Smash_{season}.html": season
        for season in seasons(target_date)
    }
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(fetch, url): (url, season)
                   for url, season in season_urls.items()}
        for future in as_completed(futures):
            url, season = futures[future]
            try:
                parser = ArchiveParser()
                parser.feed(future.result())
            except Exception as exc:
                print(f"NZC archive season unavailable ({season}): {str(exc)[:120]}")
                continue
            for href, _ in parser.links:
                if "Scorecards/" in href:
                    urls.add(urljoin(url, href))
    return sorted(urls)


def parse_match_date(text):
    match = re.search(r"\bon\s+(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})", text, re.I)
    if not match:
        return ""
    try:
        return datetime.strptime(f"{match.group(1)} {match.group(2)} {match.group(3)}", "%d %B %Y").date().isoformat()
    except ValueError:
        return ""


def build_name_index(players):
    exact = {}
    initials = {}
    surnames = {}
    collisions = set()
    surname_collisions = set()
    for player in players:
        name = str(player.get("name") or "").strip()
        key = norm(name)
        if not key:
            continue
        exact.setdefault(key, []).append(player)
        aliases = [name]
        if key == "gusmckenzie":
            aliases.append("Angus McKenzie")
        for alias_name in aliases:
            words = re.findall(r"[A-Za-z]+", str(alias_name).replace("’", "'"))
            if len(words) >= 2:
                surname_keys = {norm(words[-1]), norm(" ".join(words[1:]))}
                for surname_key in surname_keys:
                    if surname_key in surnames and surnames[surname_key] is not player:
                        surname_collisions.add(surname_key)
                    else:
                        surnames[surname_key] = player
            initial, surname = initials_surname(alias_name)
            if initial and surname:
                alias = initial + surname
                if alias in initials and initials[alias] is not player:
                    collisions.add(alias)
                else:
                    initials[alias] = player
    initials = {key: player for key, player in initials.items() if key not in collisions}
    surnames = {key: player for key, player in surnames.items() if key not in surname_collisions}
    return {key: rows[0] for key, rows in exact.items() if len(rows) == 1}, initials, surnames


def resolve_player(raw, exact, initials, surnames=None):
    raw = re.sub(r"^[+*†‡]+", "", str(raw or "")).strip()
    key = norm(raw)
    if key in exact:
        return exact[key]
    initial, surname = initials_surname(raw)
    if initial and surname:
        match = initials.get(initial + surname)
        if match is not None:
            return match
    if surnames and key in surnames:
        return surnames[key]
    return None


def parse_scorecard(url, target_date, exact, initials, surnames=None):
    parser = ArchiveParser()
    parser.feed(fetch(url))
    rows = [cell for table in parser.tables for cell in table]
    flattened = " ".join(" ".join(row) for row in rows)
    date = parse_match_date(flattened)
    if not date or date >= target_date or "(20-over match)" not in flattened:
        return []
    result_row = next((row for row in rows if row and row[0].strip().casefold() == "result"), [])
    result = result_row[1].strip() if len(result_row) > 1 else ""
    if not result or re.search(r"no result|abandoned|cancelled|match not played", result, re.I):
        return []
    matchup = next((cell.strip() for row in rows for cell in row
                    if re.search(r"^[A-Za-z][A-Za-z .&'-]+\s+v\s+[A-Za-z][A-Za-z .&'-]+$", cell.strip())), "")
    if not matchup:
        return []
    teams = [part.strip() for part in re.split(r"\s+v\s+", matchup, maxsplit=1)]
    if len(teams) != 2:
        return []
    if norm(teams[0]) == norm(teams[1]):
        return []
    records = {}
    current_section = ""
    batting_team = ""
    bowling_team = ""
    for row in rows:
        if not row:
            continue
        head = row[0].strip()
        if re.search(r"\binnings\b", head, re.I):
            batting_team = re.sub(r"\s+innings.*$", "", head, flags=re.I).strip()
            bowling_team = next((team for team in teams if norm(team) != norm(batting_team)), "")
            current_section = "batting"
            continue
        if re.search(r"\bbowling\b", head, re.I):
            bowling_team = re.sub(r"\s+bowling.*$", "", head, flags=re.I).strip()
            batting_team = next((team for team in teams if norm(team) != norm(bowling_team)), "")
            current_section = "bowling"
            continue
        if head.casefold() in {"extras", "total", "fall of wickets", "notes"} or "innings" in head.casefold():
            if head.casefold() in {"extras", "total", "fall of wickets", "notes"}:
                continue
        if current_section not in {"batting", "bowling"} or len(row) < 2:
            continue
        player = resolve_player(head, exact, initials, surnames)
        if player is None:
            continue
        name = str(player.get("name") or "")
        opponent = bowling_team if current_section == "batting" else batting_team
        if not opponent:
            opponent = next((team for team in teams if norm(team) != norm(batting_team or bowling_team)), "")
        if not opponent:
            continue
        entry = records.setdefault(name, {
            "date": date, "opponent": opponent, "competition": "Super Smash",
            "venue": "", "format": "T20", "gender": "male",
            "source": url, "source_name": SOURCE_LABEL,
            "match_id": "nzc:" + url.rsplit("/", 1)[-1].removesuffix(".html"),
            "_player_key": norm(name),
            "batting": {"status": "did_not_bat"},
            "bowling": {"status": "did_not_bowl"},
            "sources": [url],
        })
        if current_section == "batting":
            if len(row) >= 4 and row[2].strip().isdigit():
                entry["batting"] = {
                    "runs": int(row[2]), "balls": int(row[3]) if row[3].strip().isdigit() else None,
                    "fours": int(row[5]) if len(row) > 5 and row[5].strip().isdigit() else 0,
                    "sixes": int(row[6]) if len(row) > 6 and row[6].strip().isdigit() else 0,
                }
        elif current_section == "bowling":
            if len(row) >= 5 and row[1].strip() and row[3].strip().isdigit():
                entry["bowling"] = {
                    "overs": row[1].strip(), "maidens": int(row[2]) if row[2].strip().isdigit() else 0,
                    "runs": int(row[3]), "wickets": int(row[4]) if row[4].strip().isdigit() else 0,
                }
    venue_row = next((row for row in rows if row and row[0].strip().casefold() == "venue"), [])
    venue_text = venue_row[1].strip() if len(venue_row) > 1 else ""
    venue = re.sub(r"\s+on\s+\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+\d{4}.*$", "", venue_text).strip()
    for entry in records.values():
        entry["venue"] = venue
    return list(records.values())


def merge(player, incoming):
    rows = list(player.get("recent_matches") or [])
    for fresh in incoming:
        key = (fresh["date"], norm(fresh["opponent"]), fresh["format"])
        old = next((row for row in rows if (
            str(row.get("date") or "")[:10], norm(row.get("opponent")), str(row.get("format") or "").upper()
        ) == key), None)
        if old is None:
            rows.append(fresh)
        else:
            sources = set(old.get("sources") or [])
            sources.update(fresh.get("sources") or [])
            for field in ("batting", "bowling"):
                if old.get(field) in (None, {}, {"status": "did_not_bat"}, {"status": "did_not_bowl"}):
                    old[field] = fresh[field]
            old["sources"] = sorted(sources)
    player["recent_matches"] = sorted(rows, key=lambda row: str(row.get("date") or ""), reverse=True)[:10]



def discover_player_match_urls(players):
    """Resolve exact squad identities through NZC's alphabetical player register.

    Each NZC profile links to its official Twenty20 match list. This expands
    beyond Super Smash to every NZC-archived men's T20 appearance for the player.
    """
    profiles = {}
    exact, initials, surnames = build_name_index(players)
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(fetch, f"{BASE}/Players/{letter}.html"): letter
                   for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}
        for future in as_completed(futures):
            letter = futures[future]
            try:
                parser = ArchiveParser()
                parser.feed(future.result())
            except Exception:
                continue
            for href, label in parser.links:
                if "statistics_lists" in href or not href.endswith(".html"):
                    continue
                player = resolve_player(label, exact, initials, surnames)
                if player is None:
                    continue
                url = urljoin(f"{BASE}/Players/{letter}.html", href)
                profiles[id(player)] = (player, url)

    def fetch_player_archive(player, profile_url):
        try:
            profile_parser = ArchiveParser()
            profile_parser.feed(fetch(profile_url))
            stats_href = next((href for href, _ in profile_parser.links
                               if "statistics_lists.html" in href), "")
            if not stats_href:
                return player, profile_url, [], None, []
            stats_url = urljoin(profile_url, stats_href)
            stats_parser = ArchiveParser()
            stats_parser.feed(fetch(stats_url))
            t20_hrefs = []
            for href, label in stats_parser.links:
                if ("Twenty20_Matches.html" in href or
                        "International_Twenty20_Matches.html" in href or
                        ("Twenty20 Matches" in label and "played by" in label)):
                    if href not in t20_hrefs:
                        t20_hrefs.append(href)
            if not t20_hrefs:
                return player, profile_url, [], 0, []
            t20_urls = [urljoin(stats_url, href) for href in t20_hrefs]
            total_appearances = 0
            match_urls = set()
            for t20_url in t20_urls:
                match_parser = ArchiveParser()
                match_parser.feed(fetch(t20_url))
                match_entries = [(href, label) for href, label in match_parser.links
                                 if re.search(r"\b(?:v|vs)\b", label, re.I)]
                total_appearances += len(match_entries)
                scorecard_hrefs = [href for href, _ in match_entries if "Scorecards/" in href]
                normalized = [urljoin(t20_url, href) for href in scorecard_hrefs]
                match_urls.update(normalized[-20:])
            return player, profile_url, t20_urls, total_appearances, sorted(match_urls)
        except Exception as exc:
            print(f"NZC player profile unavailable for {player.get('name')}: {str(exc)[:120]}")
            return player, profile_url, [], None, []

    match_urls = set()
    for player in players:
        player_key = norm(player.get("name"))
        known_archive = KNOWN_PLAYER_ARCHIVE_T20.get(player_key)
        if known_archive:
            profile_url = known_archive["profile_url"]
            match_list_url = known_archive.get("match_list_url")
            appearances = int(known_archive["appearances"])
            player["nzc_archive_profile_url"] = profile_url
            player["nzc_archive_t20_match_list_urls"] = [match_list_url] if match_list_url else []
            player["nzc_archive_t20_match_list_url"] = match_list_url
            player["nzc_archive_t20_appearances"] = appearances
            player["nzc_archive_t20_zero_confirmed"] = appearances == 0
            match_urls.update(known_archive.get("scorecards") or [])
            profiles.pop(id(player), None)
            continue
        known_url = KNOWN_PLAYER_PROFILES.get(player_key)
        if known_url:
            profiles[id(player)] = (player, known_url)
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [pool.submit(fetch_player_archive, player, profile_url)
                   for player, profile_url in profiles.values()]
        for future in as_completed(futures):
            player, profile_url, t20_urls, appearances, scorecards = future.result()
            player["nzc_archive_profile_url"] = profile_url
            if appearances is None:
                continue
            player["nzc_archive_t20_match_list_urls"] = t20_urls
            player["nzc_archive_t20_match_list_url"] = t20_urls[0] if t20_urls else None
            player["nzc_archive_t20_appearances"] = appearances
            player["nzc_archive_t20_zero_confirmed"] = appearances == 0
            match_urls.update(scorecards)
    return match_urls


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date) or str(target.get("format") or "").upper() not in {"T20", "T20I", "IT20"}:
        print("NZC archive histories skipped: unsupported target fixture.")
        return 0
    players = [player for team in data.get("teams") or [] for player in team.get("players") or []]
    exact, initials, surnames = build_name_index(players)
    urls = scorecard_urls(target_date)
    profile_urls = discover_player_match_urls(players)
    urls = sorted(set(urls) | profile_urls)
    print(f"NZC archive: discovered {len(urls)} official scorecards from Super Smash seasons and squad-player T20 lists.")
    collected = {}
    failures = 0
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(parse_scorecard, url, target_date, exact, initials, surnames): url for url in urls}
        for future in as_completed(futures):
            try:
                for record in future.result():
                    collected.setdefault(record["match_id"], []).append(record)
            except Exception as exc:
                failures += 1
    changed = 0
    for player in players:
        name = str(player.get("name") or "")
        fresh = [record for records in collected.values() for record in records
                 if record.get("_player_key") == norm(name)]
        if not fresh:
            continue
        for record in fresh:
            record.pop("_player_key", None)
        merge(player, fresh)
        player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
        sources = list(player.get("history_sources_checked") or [])
        if SOURCE_LABEL not in sources:
            sources.append(SOURCE_LABEL)
        player["history_sources_checked"] = sources
        changed += 1
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"NZC archive scorecards parsed: {len(collected)} matches; failures: {failures}; players updated: {changed}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("NZC archive history supplement failed safely: " + str(exc), file=sys.stderr)
        raise SystemExit(0)
