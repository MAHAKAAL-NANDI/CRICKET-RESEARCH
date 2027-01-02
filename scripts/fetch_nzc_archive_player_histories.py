#!/usr/bin/env python3
"""Recover women's T20 player histories from the official New Zealand Cricket archive."""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DATA = ROOT / "data" / "research.json"
SOURCE_LABEL = "CricketArchive scorecard"
SOURCE_CHECK_LABEL = "CricketArchive NZC archive mirror"
MAX_WORKERS = 5
MAX_SCORECARDS_PER_PLAYER = 10
TIMEOUT_SECONDS = 18

# Profile IDs are copied from exact official NZC archive player pages. The
# fixture remains the source of the current published-squad display names.
PROFILE_IDS = {
    "Rebecca Burns": "1198977",
    "Rachel Bryant": "2332874",
    "Hannah Francis": "2437479",
    "Isy Parry": "2194647",
    "Neha Ramanathan": "2612894",
    "Anvi Verma": "2849935",
    "Laura Harris": "1951821",
    "Bella James": "1760421",
    "Saffron Wilson": "2209793",
    "Anika Todd": "2328883",
    "Harriett Cuttance": "2194769",
    "Hannah O'Connor": "2421925",
    "Abby Fookes": "2613112",
    "Georgie McEwan": "2613113",
    "Gemma Burleigh": "2416144",
    "Jess Kerr": "1759688",
    "Ellyse Perry": "187173",
    "Melie Kerr": "1753217",
    "Xara Jetly": "2151508",
    "Georgia Plimmer": "2194803",
    "Suzie Bates": "45878",
    "Eden Carson": "1950677",
    "Nicole Baird": "2616768",
    "Emma Black": "1950676",
    "Polly Inglis": "1202158",
}


def norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def canonical_archive_url(value):
    """Use the accessible CricketArchive mirror for NZC archive pages.

    The NZC and Blackcaps archive hosts expose the same player/scorecard IDs.
    GitHub runners receive intermittent 403/404 responses from archive.nzc.nz;
    the mirror serves the same canonical archive content and keeps the path/ID
    unchanged, so provenance remains tied to the actual fetched URL.
    """
    parsed = urllib.parse.urlsplit(str(value or "").strip())
    if parsed.scheme == "https" and (parsed.hostname or "").casefold() == "archive.nzc.nz":
        return urllib.parse.urlunsplit((
            parsed.scheme, "archive.blackcaps.co.nz", parsed.path,
            parsed.query, parsed.fragment,
        ))
    return str(value or "").strip()


class ProfileHeadingParser(HTMLParser):
    """Collect all h1/h2 headings, excluding unrelated page body text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.headings = []
        self.current_tag = None
        self.current_text = []

    def handle_starttag(self, tag, attrs):
        tag = tag.casefold()
        if tag in {"h1", "h2"} and self.current_tag is None:
            self.current_tag = tag
            self.current_text = []

    def handle_data(self, data):
        if self.current_tag:
            self.current_text.append(data)

    def handle_endtag(self, tag):
        if self.current_tag and tag.casefold() == self.current_tag:
            value = re.sub(r"\s+", " ", " ".join(self.current_text)).strip()
            if value:
                self.headings.append(value)
            self.current_tag = None
            self.current_text = []


def profile_heading_matches(html, player_name):
    """Require an exact requested name in any h1/h2 profile heading."""
    parser = ProfileHeadingParser()
    parser.feed(str(html or ""))
    wanted = norm(player_name)
    return bool(wanted and any(norm(heading) == wanted for heading in parser.headings))


def fetch(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read().decode("utf-8", "replace")


def fetch_many(urls, fetcher):
    unique = list(dict.fromkeys(str(url) for url in urls if str(url).startswith("https://")))
    results, failures = {}, {}
    if not unique:
        return results, failures
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetcher, url): url for url in unique}
        for future in as_completed(futures):
            url = futures[future]
            try:
                results[url] = future.result()
            except Exception as exc:
                failures[url] = str(exc)[:300]
    return results, failures


class AnchorParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.current_href = None
        self.current_text = []

    def handle_starttag(self, tag, attrs):
        if tag.casefold() == "a":
            self.current_href = dict(attrs).get("href")
            self.current_text = []

    def handle_data(self, data):
        if self.current_href is not None:
            self.current_text.append(data)

    def handle_endtag(self, tag):
        if tag.casefold() == "a" and self.current_href is not None:
            self.links.append((" ".join(self.current_text).strip(), self.current_href))
            self.current_href = None
            self.current_text = []


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None
        self.anchor_href = None

    def handle_starttag(self, tag, attrs):
        tag = tag.casefold()
        attrs = dict(attrs)
        if tag == "tr":
            if self.row is not None:
                self._finish_row()
            self.row = []
        elif tag in {"td", "th"}:
            if self.row is None:
                self.row = []
            self.cell = {"text": [], "hrefs": []}
        elif tag == "a" and self.cell is not None:
            self.anchor_href = attrs.get("href")
            if self.anchor_href:
                self.cell["hrefs"].append(self.anchor_href)
        elif tag == "br" and self.cell is not None:
            self.cell["text"].append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"].append(data)

    def handle_endtag(self, tag):
        tag = tag.casefold()
        if tag in {"td", "th"} and self.cell is not None:
            self.cell["text"] = re.sub(
                r"\s+", " ", " ".join(self.cell["text"])
            ).strip()
            self.row.append(self.cell)
            self.cell = None
            self.anchor_href = None
        elif tag == "tr":
            self._finish_row()

    def _finish_row(self):
        if self.row:
            self.rows.append(self.row)
        self.row = None
        self.cell = None


def cell_text(cell):
    return str((cell or {}).get("text") or "").strip()


def parse_date(value):
    text = str(value or "")
    patterns = (
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\s+(\d{4})\b",
        r"\b([A-Za-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
        r"\b(\d{4})-(\d{2})-(\d{2})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if not match:
            continue
        try:
            if pattern.endswith(r"(\d{4})-(\d{2})-(\d{2})\b"):
                return date.fromisoformat("-".join(match.groups())).isoformat()
            if match.group(1).isdigit():
                day, month, year = match.groups()
            else:
                month, day, year = match.groups()
            month_number = datetime.strptime(month[:3].title(), "%b").month
            return date(int(year), month_number, int(day)).isoformat()
        except (ValueError, TypeError):
            continue
    return ""


def parse_teams(text):
    normalized = re.sub(r"\s+", " ", str(text or "")).strip()
    match = re.search(
        r"([A-Za-z0-9&.'() -]+?)\s+v\s+([A-Za-z0-9&.'() -]+?)(?=\s+\||$)",
        normalized,
        re.I,
    )
    if not match:
        return ()
    left = match.group(1).split("|")[-1].strip(" |")
    right = match.group(2).split("|")[0].strip(" |")
    return (left, right) if left and right and norm(left) != norm(right) else ()


def parse_match_list_rows(list_url, html, target_date):
    parser = TableParser()
    parser.feed(str(html or ""))
    found = {}
    for row in parser.rows:
        text = " | ".join(cell_text(cell) for cell in row)
        links = [
            urllib.parse.urljoin(list_url, href)
            for cell in row
            for href in cell.get("hrefs", [])
            if "scorecards/" in str(href).casefold()
        ]
        if not links:
            continue
        match_date = parse_date(text)
        if not match_date or match_date >= target_date:
            continue
        teams = parse_teams(text)
        if not teams:
            continue
        competition = ""
        for part in text.split("|"):
            if re.search(r"super smash|twenty20|t20", part, re.I):
                competition = part.strip()
                break
        venue_match = re.search(r"\bat\s+(.+?)(?=\s+\||$)", text, re.I)
        venue = venue_match.group(1).strip() if venue_match else ""
        result = ""
        for part in text.split("|"):
            if re.search(r"won by|match tied|tied|no result|abandoned|cancelled|dls", part, re.I):
                result = part.strip()
                break
        format_name = "T20I" if re.search(r"international|t20i|world cup", list_url + " " + text, re.I) else "T20"
        for scorecard_url in links:
            found[scorecard_url] = {
                "scorecard_url": scorecard_url,
                "date": match_date,
                "teams": teams,
                "competition": competition,
                "venue": venue,
                "result": result,
                "format": format_name,
                "list_url": list_url,
            }
    return sorted(found.values(), key=lambda item: item["date"], reverse=True)


def discover_match_list_urls(profile_url, stats_html):
    parser = AnchorParser()
    parser.feed(str(stats_html or ""))
    urls = []
    for label, href in parser.links:
        label = str(label or "")
        href = str(href or "")
        if not href or not re.search(r"twenty20.*matches|super.?smash.*matches|t20.*matches", label, re.I):
            continue
        url = urllib.parse.urljoin(profile_url, href)
        host = urllib.parse.urlsplit(url).hostname or ""
        if host.casefold() not in {"archive.nzc.nz", "archive.blackcaps.co.nz"}:
            continue
        urls.append(url)
    if not urls:
        urls.append(urllib.parse.urljoin(profile_url, "Womens_Twenty20_Matches.html"))
        urls.append(urllib.parse.urljoin(profile_url, "Womens_Super_Smash_Matches.html"))
    return list(dict.fromkeys(urls))


def profile_id_from_href(value):
    match = re.search(r"/Players/\d+/(\d+)(?:/|\.html)", str(value or ""), re.I)
    return match.group(1) if match else ""


def parse_int(value):
    text = str(value or "").strip().replace(",", "")
    if not text or text in {"-", "—", "–"}:
        return 0
    match = re.search(r"-?\d+", text)
    return int(match.group(0)) if match else 0


def parse_float(value):
    text = str(value or "").strip().replace(",", "")
    if not text or text in {"-", "—", "–"}:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(match.group(0)) if match else None


def header_map(cells):
    return {
        re.sub(r"[^a-z0-9]+", "", cell_text(cell).casefold()): index
        for index, cell in enumerate(cells)
        if cell_text(cell)
    }


def value_at(cells, mapping, names, default_index=None):
    for name in names:
        key = re.sub(r"[^a-z0-9]+", "", name.casefold())
        if key in mapping and mapping[key] < len(cells):
            return cell_text(cells[mapping[key]])
    if default_index is not None and default_index < len(cells):
        return cell_text(cells[default_index])
    return ""


def parse_batting_row(cells, mapping):
    text = " ".join(cell_text(cell) for cell in cells).casefold()
    if "did not bat" in text or "not batted" in text:
        return {"status": "did_not_bat"}
    dismissal = cell_text(cells[1]) if len(cells) > 1 else ""
    return {
        "runs": parse_int(value_at(cells, mapping, ["runs"], 2)),
        "balls": parse_int(value_at(cells, mapping, ["balls"], 3)),
        "minutes": parse_int(value_at(cells, mapping, ["mins", "minutes"], 4)),
        "fours": parse_int(value_at(cells, mapping, ["4s", "fours"], 5)),
        "sixes": parse_int(value_at(cells, mapping, ["6s", "sixes"], 6)),
        "strike_rate": parse_float(value_at(cells, mapping, ["s-rate", "strike rate"], 8)),
        "dismissal": dismissal,
        "status": "not_out" if "not out" in dismissal.casefold() else "batted",
    }


def parse_bowling_row(cells, mapping):
    text = " ".join(cell_text(cell) for cell in cells).casefold()
    if "did not bowl" in text or "not bowled" in text:
        return {"status": "did_not_bowl"}
    return {
        "overs": value_at(cells, mapping, ["overs", "o"], 1),
        "maidens": parse_int(value_at(cells, mapping, ["mdns", "maidens", "m"], 2)),
        "runs": parse_int(value_at(cells, mapping, ["runs", "r"], 3)),
        "wickets": parse_int(value_at(cells, mapping, ["wkts", "wickets", "w"], 4)),
        "wides": parse_int(value_at(cells, mapping, ["wides", "wd"], 5)),
        "no_balls": parse_int(value_at(cells, mapping, ["no-balls", "noballs", "nb"], 6)),
        "economy": parse_float(value_at(cells, mapping, ["econ", "economy"], len(cells) - 1)),
    }


def scorecard_metadata(rows, list_row):
    all_text = " | ".join(cell_text(cell) for row in rows for cell in row)
    teams = list_row.get("teams") or parse_teams(all_text)
    match_date = list_row.get("date") or parse_date(all_text)
    venue = list_row.get("venue") or ""
    result = list_row.get("result") or ""
    competition = list_row.get("competition") or ""
    for row in rows:
        texts = [cell_text(cell) for cell in row]
        if not texts:
            continue
        label = texts[0].casefold().strip(": ")
        value = " ".join(texts[1:]).strip()
        if label in {"venue", "ground"} and value:
            venue = venue or value
        elif label == "result" and value:
            result = result or value
        elif label in {"competition", "series"} and value:
            competition = competition or value
    if not result:
        match = re.search(
            r"((?:[A-Za-z0-9&.' -]+)\s+won by\s+[A-Za-z0-9&.' -]+|match tied|tied|no result|abandoned|cancelled|DLS[^|]*)",
            all_text,
            re.I,
        )
        if match:
            result = match.group(1).strip()
    return teams, match_date, venue, result, competition


def parse_scorecard(html, scorecard_url, list_row, target_profiles, retrieved_at):
    parser = TableParser()
    parser.feed(str(html or ""))
    rows = parser.rows
    teams, match_date, venue, result, competition = scorecard_metadata(rows, list_row)
    if len(teams) != 2 or not match_date:
        return {}
    if match_date >= str(list_row.get("target_date") or "9999-12-31"):
        return {}
    result_lower = str(result or "").casefold()
    if re.search(r"\bno result\b|\babandoned\b|\bcancelled\b|\bdls\b|duckworth|revised target|rain rule", result_lower):
        return {}
    if not result_lower:
        return {}

    scorecard_id_match = re.search(r"/(\d+)\.html(?:$|\?)", urllib.parse.urlsplit(scorecard_url).path)
    if not scorecard_id_match:
        return {}
    scorecard_id = scorecard_id_match.group(1)
    digest = hashlib.sha256(str(html).encode("utf-8")).hexdigest()
    batting_by_id, bowling_by_id = {}, {}
    current_section = ""
    current_team = ""
    current_headers = {}

    for row in rows:
        cells = row
        texts = [cell_text(cell) for cell in cells]
        if not texts:
            continue
        first = texts[0].strip()
        first_lower = first.casefold()

        if first_lower.endswith(" innings"):
            current_section = "batting"
            current_team = first[:-8].strip()
            current_headers = {}
            continue
        if first_lower.endswith(" bowling"):
            current_section = "bowling"
            current_team = first[:-8].strip()
            current_headers = {}
            continue

        normalized_headers = header_map(cells)
        if current_section == "batting" and "runs" in normalized_headers and "balls" in normalized_headers:
            current_headers = normalized_headers
            continue
        if current_section == "bowling" and ("overs" in normalized_headers or "o" in normalized_headers) and (
            "wkts" in normalized_headers or "wickets" in normalized_headers or "w" in normalized_headers
        ):
            current_headers = normalized_headers
            continue

        if first_lower in {"extras", "total", "fall of wickets", "fall of wicket", "partnerships"}:
            continue
        if not current_section or not current_team:
            continue

        row_ids = []
        if cells:
            row_ids = [
                profile_id_from_href(href)
                for href in cells[0].get("hrefs", [])
            ]
        if current_section == "batting" and "did not bat" in " ".join(texts).casefold():
            row_ids = [
                profile_id_from_href(href)
                for cell in cells
                for href in cell.get("hrefs", [])
            ]
            for player_id in set(row_ids):
                if player_id in target_profiles:
                    batting_by_id[player_id] = {
                        "team": current_team,
                        "batting": {"status": "did_not_bat"},
                    }
            continue

        for player_id in set(row_ids):
            if player_id not in target_profiles:
                continue
            if current_section == "batting":
                batting_by_id[player_id] = {
                    "team": current_team,
                    "batting": parse_batting_row(cells, current_headers),
                }
            else:
                bowling_by_id[player_id] = {
                    "team": current_team,
                    "bowling": parse_bowling_row(cells, current_headers),
                }

    records = {}
    for player_id in set(batting_by_id) | set(bowling_by_id):
        batting_entry = batting_by_id.get(player_id) or {}
        bowling_entry = bowling_by_id.get(player_id) or {}
        player_teams = {
            str(entry.get("team") or "").strip()
            for entry in (batting_entry, bowling_entry)
            if entry.get("team")
        }
        if len(player_teams) != 1:
            continue
        player_team = next(iter(player_teams))
        if norm(player_team) == norm(teams[0]):
            opponent = teams[1]
        elif norm(player_team) == norm(teams[1]):
            opponent = teams[0]
        else:
            continue
        batting = batting_entry.get("batting") or {"status": "did_not_bat"}
        bowling = bowling_entry.get("bowling") or {"status": "did_not_bowl"}
        list_format = str(list_row.get("format") or "T20").upper()
        record = {
            "date": match_date,
            "match_date": match_date,
            "team": player_team,
            "opponent": opponent,
            "competition": competition,
            "venue": venue,
            "format": list_format if list_format in {"T20", "T20I", "IT20"} else "T20",
            "gender": "female",
            "source": scorecard_url,
            "source_url": scorecard_url,
            "sources": [scorecard_url],
            "source_name": SOURCE_LABEL,
            "match_id": "nzc_archive_scorecard:" + scorecard_id,
            "source_match_id": scorecard_id,
            "source_page_sha256": digest,
            "fetched_at": retrieved_at,
            "result": result,
            "batting": batting,
            "bowling": bowling,
            "player_profile_url": target_profiles[player_id]["profile_url"],
            "player_profile_id": player_id,
            "match_list_url": list_row.get("list_url"),
        }
        records[player_id] = record
    return records


def main(fetcher=None):
    fetcher = fetcher or fetch
    if not DATA.exists():
        print("NZC archive player histories skipped: research data file is missing.", file=sys.stderr)
        return 0
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("NZC archive player histories skipped: invalid target date.", file=sys.stderr)
        return 0

    configured = target.get("nzc_archive_player_profiles") or {}
    configured_profile_names = target.get("nzc_archive_player_profile_names") or {}
    configured_alias_sources = target.get("nzc_archive_player_profile_alias_sources") or {}
    fixture_path = ROOT / "data" / "fixture.json"
    if fixture_path.exists():
        fixture_data = json.loads(fixture_path.read_text(encoding="utf-8"))
        fixture_target = fixture_data.get("target_match") or {}
        configured = configured or fixture_target.get("nzc_archive_player_profiles") or {}
        configured_profile_names = configured_profile_names or fixture_target.get("nzc_archive_player_profile_names") or {}
        configured_alias_sources = configured_alias_sources or fixture_target.get("nzc_archive_player_profile_alias_sources") or {}
    configured_by_name = {norm(name): canonical_archive_url(url) for name, url in configured.items()}
    profile_name_by_name = {
        norm(name): str(profile_name).strip()
        for name, profile_name in configured_profile_names.items()
        if str(profile_name).strip()
    }
    alias_source_by_name = {
        norm(name): str(source_url).strip()
        for name, source_url in configured_alias_sources.items()
        if str(source_url).strip()
    }
    players = []
    target_profiles = {}
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            profile_url = configured_by_name.get(norm(name))
            if not profile_url:
                continue
            player_id = profile_id_from_href(profile_url)
            if not player_id:
                continue
            profile_name = profile_name_by_name.get(norm(name), name)
            identity_source_url = alias_source_by_name.get(norm(name), "")
            entry = {
                "name": name, "profile_name": profile_name,
                "identity_source_url": identity_source_url, "player": player,
                "profile_url": profile_url, "player_id": player_id,
            }
            players.append(entry)
            target_profiles[player_id] = {
                "name": name, "profile_name": profile_name,
                "identity_source_url": identity_source_url,
                "profile_url": profile_url, "player": player,
            }

    if not players:
        print("NZC archive player histories: no exact published-squad profile URLs are configured.")
        return 0

    retrieved_at = datetime.now(timezone.utc).isoformat()
    profile_html, profile_failures = fetch_many([entry["profile_url"] for entry in players], fetcher)
    stats_urls = {}
    failures = {}
    verified_profiles = set()
    for entry in players:
        name, profile_url, player_id = entry["name"], entry["profile_url"], entry["player_id"]
        html = profile_html.get(profile_url)
        if not html:
            failures[name] = profile_failures.get(profile_url, "official NZC archive profile page unavailable")
            continue
        expected_profile_name = entry.get("profile_name") or name
        if norm(expected_profile_name) != norm(name):
            alias_source = entry.get("identity_source_url") or ""
            if not alias_source.startswith("https://www.sporty.co.nz/cricketwellington/"):
                failures[name] = "profile-name alias lacks an official Cricket Wellington identity source"
                continue
        if not profile_heading_matches(html, expected_profile_name):
            failures[name] = "official NZC archive profile heading did not exactly confirm the requested player identity"
            continue
        verified_profiles.add(player_id)
        stats_urls[profile_url] = urllib.parse.urljoin(profile_url, "statistics_lists.html")

    stats_html, stats_failures = fetch_many(stats_urls.values(), fetcher)
    list_urls_by_player = {}
    for entry in players:
        if entry["player_id"] not in verified_profiles:
            continue
        stats_url = stats_urls.get(entry["profile_url"])
        html = stats_html.get(stats_url)
        list_urls = discover_match_list_urls(entry["profile_url"], html) if html else [
            urllib.parse.urljoin(entry["profile_url"], "Womens_Twenty20_Matches.html"),
            urllib.parse.urljoin(entry["profile_url"], "Womens_Super_Smash_Matches.html"),
        ]
        list_urls_by_player[entry["player_id"]] = list_urls

    all_list_urls = [url for urls in list_urls_by_player.values() for url in urls]
    list_html, list_failures = fetch_many(all_list_urls, fetcher)
    rows_by_player = {}
    for player_id, list_urls in list_urls_by_player.items():
        all_rows = {}
        for list_url in list_urls:
            html = list_html.get(list_url)
            if not html:
                continue
            for row in parse_match_list_rows(list_url, html, target_date):
                all_rows[row["scorecard_url"]] = row
        rows_by_player[player_id] = sorted(
            all_rows.values(), key=lambda item: item["date"], reverse=True
        )[:MAX_SCORECARDS_PER_PLAYER]

    selected_by_player = {
        player_id: {row["scorecard_url"] for row in rows}
        for player_id, rows in rows_by_player.items()
    }
    scorecard_metadata_by_url = {}
    for rows in rows_by_player.values():
        for row in rows:
            scorecard_metadata_by_url.setdefault(row["scorecard_url"], row)

    scorecard_html, scorecard_failures = fetch_many(scorecard_metadata_by_url, fetcher)
    records_by_player = {player_id: [] for player_id in target_profiles}
    for scorecard_url, html in scorecard_html.items():
        list_row = dict(scorecard_metadata_by_url[scorecard_url])
        list_row["target_date"] = target_date
        parsed = parse_scorecard(html, scorecard_url, list_row, target_profiles, retrieved_at)
        for player_id, record in parsed.items():
            if scorecard_url in selected_by_player.get(player_id, set()):
                records_by_player.setdefault(player_id, []).append(record)

    updated = 0
    data_changed = False
    for entry in players:
        name, player_id = entry["name"], entry["player_id"]
        player = entry["player"]
        player["nzc_archive_profile_verified"] = player_id in verified_profiles
        if player_id in verified_profiles:
            data_changed = True
            if entry.get("identity_source_url"):
                player["nzc_archive_profile_identity_source_url"] = entry["identity_source_url"]
            # A verified official profile resolves identity even when Google
            # could not discover an ESPN profile for this domestic player.
            sources = list(player.get("history_sources_checked") or [])
            if SOURCE_CHECK_LABEL not in sources:
                sources.append(SOURCE_CHECK_LABEL)
            player["history_sources_checked"] = sources

        fresh = records_by_player.get(player_id) or []
        if fresh:
            try:
                from scripts.fetch_google_player_histories import merge_history_records
                merged = merge_history_records(player.get("recent_matches") or [], fresh, retrieved_at)
            except Exception:
                merged = list(player.get("recent_matches") or []) + fresh
            merged.sort(key=lambda row: str(row.get("date") or row.get("match_date") or ""), reverse=True)
            player["recent_matches"] = merged[:10]
            player["history_checked_at"] = retrieved_at
            player["history_sources_checked"] = list(dict.fromkeys(
                list(player.get("history_sources_checked") or []) + [SOURCE_CHECK_LABEL]
            ))
            player["history_status"] = "complete_last_10" if len(player["recent_matches"]) >= 10 else (
                "partial_verified_history" if player["recent_matches"] else "no_verified_records_in_checked_sources"
            )
            player["nzc_archive_match_count"] = len(fresh)
            player["nzc_archive_scorecard_urls"] = sorted(
                {row["source_url"] for row in fresh}
            )
            failures.pop(name, None)
            updated += 1
            data_changed = True
            print(f"NZC archive player history: {name} added {len(fresh)} scorecards; retained {len(player['recent_matches'])}/10.")
        elif player_id in verified_profiles and name not in failures:
            failures[name] = "official NZC archive profile verified, but no eligible T20 scorecards were parsed"

    data["nzc_archive_player_history_checked_at"] = retrieved_at
    data["nzc_archive_player_history_updated_count"] = updated
    data["nzc_archive_player_history_failures"] = failures
    data["nzc_archive_player_history_fetch_failures"] = {
        **{url: reason for url, reason in stats_failures.items()},
        **{url: reason for url, reason in list_failures.items()},
        **{url: reason for url, reason in scorecard_failures.items()},
    }
    data_changed = True
    if data_changed:
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        "NZC archive player-history collector: "
        f"{updated}/{len(players)} players updated; "
        f"{len(verified_profiles)}/{len(players)} official profile identities verified; "
        f"{len(failures)} player gaps; "
        f"{len(scorecard_metadata_by_url)} distinct official scorecards fetched."
    )
    for player_name, reason in sorted(failures.items()):
        print(f"NZC archive player-history gap — {player_name}: {reason}")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("NZC archive player-history collection failed safely: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
