#!/usr/bin/env python3
"""Recover exact Top End T20 appearances from Northern Territory Cricket scorecards.

Cricclubs hosts the Northern Territory Cricket competition's official match
scorecards. Player-record pages are discovery indexes only: every candidate is
fetched again and accepted only when the scorecard identifies the exact player,
Top End T20 competition, completed result and pre-fixture date.
"""
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
SNAPSHOT_PATH = ROOT / "data" / "evidence" / "perth-scorchers-sydney-thunder-2026-12-30-player-history-snapshots.json"
BASE = "https://cricclubs.com/NTD"
CLUB_ID = "1001105"
# IDs are taken from the named player's Northern Territory Cricket player page.
KNOWN_PLAYER_IDS = {
    "joelcurtis": "4490271",
    "albertesterhuysen": "6131206",
    "matthennig": "4490252",
    "michaelarcher": "6131190",
    "oliverpeake": "6131191",
    "corerocchiccioli": "6131209",
    "brycejackson": "4490274",
    "fergusoneill": "3544519",
    "joshbrown": "4490247",
    "willsutherland": "4490245",
    "callumstow": "4490283",
    "harrydixon": "3544502",
    "jordansilk": "6129332",
    "samelliott": "4490261",
    "jakefrasermcgurk": "3544514",
}


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = {"text": [], "links": []}
        elif tag == "a" and self.cell is not None:
            self.anchor = {"href": attrs.get("href") or "", "text": []}

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor["text"].append(data)
        if self.cell is not None:
            self.cell["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            self.cell["links"].append({
                "href": self.anchor["href"],
                "text": " ".join(" ".join(self.anchor["text"]).split()),
            })
            self.anchor = None
        elif tag in {"td", "th"} and self.cell is not None:
            self.cell["text"] = " ".join(" ".join(self.cell["text"]).split())
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            if self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


class VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        value = " ".join(str(data or "").split())
        if value:
            self.parts.append(value)


def fetch(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status) + " for " + url)
        return response.read().decode("utf-8", errors="replace")


def parse_record_table(html, kind):
    parser = TableParser()
    parser.feed(html)
    for table in parser.tables:
        if not table:
            continue
        headers = [norm(cell.get("text")) for cell in table[0]]
        if "matchdate" not in headers or "scorecard" not in headers:
            continue
        index = {name: headers.index(name) for name in headers}
        rows = {}
        for cells in table[1:]:
            if len(cells) < len(headers):
                continue
            scorecard_cell = cells[index["scorecard"]]
            match = next((re.search(r"matchId=(\d+)", link.get("href", "")) for link in scorecard_cell.get("links", [])), None)
            if not match:
                continue
            match_id = match.group(1)
            row = {
                "match_id": match_id,
                "date": cells[index["matchdate"]].get("text", ""),
                "team": cells[index["team"]].get("text", "") if "team" in index else "",
                "opponent": cells[index["against"]].get("text", "") if "against" in index else "",
            }
            if kind == "batting":
                row["batting"] = {
                    "runs_text": cells[index["runs"]].get("text", "") if "runs" in index else "",
                    "balls_text": cells[index["balls"]].get("text", "") if "balls" in index else "",
                    "fours_text": cells[index["4s"]].get("text", "") if "4s" in index else "",
                    "sixes_text": cells[index["6s"]].get("text", "") if "6s" in index else "",
                }
            else:
                row["bowling"] = {
                    "overs_text": cells[index["overs"]].get("text", "") if "overs" in index else "",
                    "runs_text": cells[index["runs"]].get("text", "") if "runs" in index else "",
                    "wickets_text": cells[index["wkts"]].get("text", "") if "wkts" in index else "",
                }
            rows[match_id] = row
        return rows
    return {}


def parse_date(value):
    for fmt in ("%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def number(value):
    match = re.search(r"-?\d+", str(value or "").replace(",", ""))
    return int(match.group()) if match else None


def batting_stats(value):
    runs_text = str(value.get("runs_text") or "").strip()
    balls_text = str(value.get("balls_text") or "").strip()
    if "dnb" in runs_text.casefold() or "dnb" in balls_text.casefold():
        return {"status": "did_not_bat"}
    runs = number(runs_text)
    balls = number(balls_text)
    if runs is None or balls is None:
        return {"status": "batting_figures_not_reported"}
    fours = number(value.get("fours_text"))
    sixes = number(value.get("sixes_text"))
    return {
        "runs": runs, "balls": balls,
        "fours": fours if fours is not None else 0,
        "sixes": sixes if sixes is not None else 0,
        "strike_rate": round(runs * 100 / balls, 2) if balls else 0,
        "not_out": "*" in runs_text,
    }


def bowling_stats(value):
    if not value:
        return {"status": "did_not_bowl"}
    overs = str(value.get("overs_text") or "").strip()
    runs = number(value.get("runs_text"))
    wickets = number(value.get("wickets_text"))
    if not overs or runs is None or wickets is None:
        return {"status": "bowling_figures_not_reported"}
    balls_match = re.fullmatch(r"(\d+)(?:\.(\d))?", overs)
    balls = int(balls_match.group(1)) * 6 + int(balls_match.group(2) or 0) if balls_match else None
    return {
        "overs": overs, "runs": runs, "wickets": wickets,
        "economy": round(runs / (balls / 6), 2) if balls else None,
    }


def scorecard_is_valid(html, player_name):
    parser = VisibleTextParser()
    parser.feed(html)
    text = " ".join(parser.parts)
    folded = text.casefold()
    if norm(player_name) not in norm(text):
        return False
    is_top_end = "top end t20" in folded or "2024 top end series" in folded
    is_t20 = "t20" in folded or bool(re.search(r"\\b20\\s+overs?\\s+maximum\\b", folded))
    if not (is_top_end and is_t20):
        return False
    if (any(term in folded for term in ("no result", "abandoned", "match abandoned", "cancelled"))
            or re.search(r"\bdls\b|duckworth|revised target|rain rule", folded)):
        return False
    return bool(re.search(r"won by|tied|tie", folded))


def verify_snapshot_excerpt(item):
    excerpt = str(item.get("content_excerpt") or "")
    expected = str(item.get("content_sha256") or "")
    return bool(excerpt and re.fullmatch(r"[0-9a-f]{64}", expected)
                and hashlib.sha256(excerpt.encode("utf-8")).hexdigest() == expected)


def load_fixture_snapshot(data):
    if not SNAPSHOT_PATH.exists():
        return None
    snapshot = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    target_key = "|".join(str(match.get(key) or "") for key in ("team_1", "team_2", "date"))
    if snapshot.get("target_match_key") != target_key or snapshot.get("target_date") != str(match.get("date") or ""):
        return None
    try:
        retrieved = datetime.fromisoformat(str(snapshot["retrieved_at"]).replace("Z", "+00:00"))
        expires = datetime.fromisoformat(str(snapshot["expires_at"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        return None
    now = datetime.now(timezone.utc)
    if retrieved > now + timedelta(minutes=5) or expires <= now or now - retrieved > timedelta(hours=48):
        return None
    for pages in (snapshot.get("player_all_pages") or {}).values():
        for item in pages.values():
            if not verify_snapshot_excerpt(item):
                return None
    for collection in ("scorecards", "ca_scorecards"):
        for item in (snapshot.get(collection) or {}).values():
            if not verify_snapshot_excerpt(item):
                return None
    for item in (snapshot.get("career_profiles") or {}).values():
        snippet = str(item.get("snippet") or "")
        if (not snippet or hashlib.sha256(snippet.encode("utf-8")).hexdigest() != item.get("content_sha256")
                or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("content_sha256") or ""))):
            return None
    return snapshot


def fixture_snapshot_records(snapshot, player, target_date):
    name = str(player.get("name") or "").strip()
    rows = (snapshot.get("players") or {}).get(name) or []
    if not rows:
        return []
    page = (snapshot.get("player_all_pages") or {}).get(name) or {}
    batting_page = page.get("batting") or {}
    bowling_page = page.get("bowling") or {}
    if not verify_snapshot_excerpt(batting_page) or not verify_snapshot_excerpt(bowling_page):
        return []
    if f"playerId={KNOWN_PLAYER_IDS.get(norm(name))}" not in str(batting_page.get("source_url") or ""):
        return []
    if name == "Joel Curtis" and "Bowling Records Not Available" not in bowling_page.get("content_excerpt", ""):
        return []
    verified = []
    for record in rows:
        match_id = str(record.get("match_id") or "")
        prefix, separator, raw_id = match_id.partition(":")
        if prefix != "cricclubs_ntd" or not separator or not raw_id:
            continue
        scorecard = (snapshot.get("scorecards") or {}).get(raw_id)
        if not scorecard or not verify_snapshot_excerpt(scorecard):
            continue
        parsed = urlparse(str(scorecard.get("source_url") or ""))
        excerpt = str(scorecard.get("content_excerpt") or "")
        if parsed.scheme != "https" or (parsed.hostname or "").removeprefix("www.") != "cricclubs.com" or not parsed.path.startswith("/NTD/"):
            continue
        if "Top End T20 Series" not in excerpt or not re.search(r"won by|tied", excerpt, re.I):
            continue
        if re.search(r"no result|abandoned|cancelled|\bdls\b|duckworth|revised target|rain rule", excerpt, re.I):
            continue
        if scorecard.get("content_sha256") != record.get("source_digest"):
            continue
        cross_reference = "player-record table cross-reference" in str(scorecard.get("verification_method") or "")
        if cross_reference:
            # Match 1152's indexed official scorecard summary omits player rows;
            # the player-specific official batting table links this exact match ID.
            # The page is identity-bound by its exact playerId in source_url.
            # Player-record tables omit the player's name from each row, so
            # require the exact scorecard matchId cross-reference only here.
            if f"matchId={raw_id}" not in batting_page.get("content_excerpt", ""):
                continue
        elif name not in excerpt or name not in (scorecard.get("players_present") or []):
            continue
        if (record.get("format") != "T20" or record.get("gender") != "male"
                or not record.get("date") or record.get("date") >= target_date
                or not record.get("opponent") or not isinstance(record.get("batting"), dict)
                or not isinstance(record.get("bowling"), dict)
                or record.get("source") != scorecard.get("source_url")):
            continue
        verified.append(record)
    return verified


def apply_fixture_snapshot(player, snapshot, target_date):
    fresh = fixture_snapshot_records(snapshot, player, target_date)
    if not fresh:
        return 0
    merged = {}
    for record in fresh + (player.get("recent_matches") or []):
        key = (str(record.get("date") or ""), norm(record.get("opponent")), str(record.get("format") or ""))
        if key not in merged or record in fresh:
            merged[key] = record
    ordered = sorted(merged.values(), key=lambda item: str(item.get("date") or ""), reverse=True)[:10]
    player["recent_matches"] = ordered
    player["history_required_records"] = 10
    player["history_verified_records"] = len(ordered)
    player["history_status"] = "complete_last_10" if len(ordered) >= 10 else "partial_verified_history"
    player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    sources = list(player.get("history_sources_checked") or [])
    label = "Northern Territory Cricket Top End T20 scorecard evidence snapshot"
    if label not in sources:
        sources.append(label)
    player["history_sources_checked"] = sources
    player["history_coverage_note"] = (
        f"{len(ordered)} verified T20 scorecards retained; fixture-scoped source excerpts are SHA-256 checked."
    )
    return len(fresh)


def collect_player(player, target_date):
    name = str(player.get("name") or "").strip()
    player_id = KNOWN_PLAYER_IDS.get(norm(name))
    if not player_id:
        return 0
    batting_url = f"{BASE}/playerAllBattingRecords.do?playerId={player_id}&clubId={CLUB_ID}"
    bowling_url = f"{BASE}/playerAllBowlingRecords.do?playerId={player_id}&clubId={CLUB_ID}"
    batting_rows = parse_record_table(fetch(batting_url), "batting")
    bowling_rows = parse_record_table(fetch(bowling_url), "bowling")
    candidates = sorted(set(batting_rows) | set(bowling_rows))
    fresh = []
    for match_id in candidates:
        bat = batting_rows.get(match_id, {})
        bowl = bowling_rows.get(match_id, {})
        row = bat or bowl
        date = parse_date(row.get("date"))
        if not date or date >= target_date:
            continue
        if bat and bowl and (bat.get("date") != bowl.get("date")
                             or norm(bat.get("team")) != norm(bowl.get("team"))
                             or norm(bat.get("opponent")) != norm(bowl.get("opponent"))):
            continue
        scorecard_url = f"{BASE}/viewScorecard.do?matchId={match_id}&clubId={CLUB_ID}"
        html = fetch(scorecard_url)
        if not scorecard_is_valid(html, name):
            continue
        batting = batting_stats(bat.get("batting") or {})
        bowling = bowling_stats(bowl.get("bowling") or {})
        if batting.get("status") == "batting_figures_not_reported":
            continue
        fresh.append({
            "date": date,
            "match_date": date,
            "opponent": row.get("opponent") or "Opponent not listed",
            "competition": "Top End T20 Series",
            "format": "T20",
            "gender": "male",
            "source": scorecard_url,
            "source_url": scorecard_url,
            "sources": [scorecard_url, batting_url, bowling_url],
            "match_id": "cricclubs_ntd:" + match_id,
            "source_name": "Northern Territory Cricket Top End T20 scorecard",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "batting": batting,
            "bowling": bowling,
        })
    merged = {}
    for record in fresh + (player.get("recent_matches") or []):
        key = (str(record.get("date") or ""), norm(record.get("opponent")), str(record.get("format") or ""))
        if key not in merged or record in fresh:
            merged[key] = record
    ordered = sorted(merged.values(), key=lambda item: str(item.get("date") or ""), reverse=True)[:10]
    if ordered:
        player["recent_matches"] = ordered
        player["history_required_records"] = 10
        player["history_verified_records"] = len(ordered)
        player["history_status"] = "complete_last_10" if len(ordered) >= 10 else "partial_verified_history"
        player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
        sources = list(player.get("history_sources_checked") or [])
        if "Northern Territory Cricket Top End T20 scorecards" not in sources:
            sources.append("Northern Territory Cricket Top End T20 scorecards")
        player["history_sources_checked"] = sources
        player["history_coverage_note"] = f"{len(ordered)} verified T20 scorecards retained after exact-player scorecard validation."
    return len(fresh)


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    target_date = str(match.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("Northern Territory Cricket Top End history skipped: invalid target date.")
        return 0
    changed = 0
    failures = {}
    snapshot = load_fixture_snapshot(data)
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            if norm(player.get("name")) not in KNOWN_PLAYER_IDS:
                continue
            name = str(player.get("name") or "")
            try:
                count = collect_player(player, target_date)
                changed += bool(count)
                print(f"{name}: Northern Territory Cricket supplied {count} live-verified Top End T20 scorecards.")
            except Exception as exc:
                failures[name] = str(exc)[:240]
                print(f"Northern Territory Cricket live source unavailable for {name}: {str(exc)[:240]}")
            if snapshot:
                try:
                    count = apply_fixture_snapshot(player, snapshot, target_date)
                    if count:
                        changed += 1
                        failures.pop(name, None)
                        print(f"{name}: applied {count} SHA-256-verified fixture-scoped Top End T20 scorecard records.")
                except Exception as exc:
                    failures[name] = str(exc)[:240]
                    print(f"Northern Territory Cricket evidence snapshot rejected for {name}: {str(exc)[:240]}")
    data["northern_territory_cricket_history_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["northern_territory_cricket_history_target_key"] = "|".join(
        str(match.get(key) or "") for key in ("team_1", "team_2", "date")
    )
    data["northern_territory_cricket_history_failures"] = failures
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Northern Territory Cricket Top End history updated {changed} players; failures: {len(failures)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
