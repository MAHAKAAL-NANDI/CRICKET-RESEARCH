#!/usr/bin/env python3
"""Supplement men's T20 player histories from official PCB Top End scorecards."""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DATA = ROOT / "data" / "research.json"

from scripts.history_verification import build_verification, verify_record
BASE = "https://www.pcb.com.pk"
# PCB tournament archives. The 2024 tour archive contains 30 Top End T20
# fixtures among a mixed-format tour; the 2025 archive contains seven
# Pakistan Shaheens fixtures. Every candidate scorecard is format-checked.
TOURNAMENT_MATCH_ID_RANGES = {
    1371: range(35650, 35680),
    1412: range(36193, 36200),
}
UA = "Mozilla/5.0 (compatible; NandiCricketResearch/1.0)"


def norm(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).split())


def is_t20_fixture_format(value):
    """Accept T20 fixture labels with explicit men's/women's prefixes."""
    normalized = str(value or "").strip().upper().replace("’", "'")
    normalized = re.sub(r"^(?:MEN'?S?|WOMEN'?S?|MALE|FEMALE)\s+", "", normalized)
    compact = re.sub(r"[^A-Z0-9]", "", normalized)
    return compact.startswith(("T20", "IT20"))


def clean_name(value):
    return re.sub(r"\s+[*†‡]+\s*$", "", str(value or "")).strip()


def number(value):
    try:
        return int(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def decimal(value):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


class ScorecardTables(HTMLParser):
    """Capture table rows, including nested h4 labels used by PCB scorecards."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None
        self.in_cell = False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = []
            self.in_cell = True
        elif tag == "br" and self.in_cell and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data):
        if self.in_cell and self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.in_cell:
            self.row.append(" ".join(" ".join(self.cell or []).split()))
            self.cell = None
            self.in_cell = False
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def parse_scorecard(html, url, wanted, target_date):
    parser = ScorecardTables()
    parser.feed(html)
    innings = []
    active_innings = None
    match_date = None
    venue = ""
    for table in parser.tables:
        if not table:
            continue
        first_row = table[0]
        heading = " ".join(first_row).strip()
        match = re.search(r"(.+?)\s+Innings\b", heading, re.I)
        if match:
            active_innings = clean_name(match.group(1))
            innings.append({"team": active_innings, "batting": {}, "bowling": {}})
            current = innings[-1]
            for row in table[1:]:
                if len(row) >= 3 and row[0].strip().isdigit():
                    player = clean_name(row[1])
                    key = norm(player)
                    if not player:
                        continue
                    stats = {}
                    runs = number(row[3]) if len(row) > 3 else None
                    balls = number(row[5]) if len(row) > 5 else None
                    if runs is None:
                        stats = {"status": "did_not_bat"}
                    else:
                        stats = {
                            "runs": runs,
                            "balls": balls,
                            "fours": number(row[6]) or 0 if len(row) > 6 else 0,
                            "sixes": number(row[7]) or 0 if len(row) > 7 else 0,
                        }
                        sr = decimal(row[8]) if len(row) > 8 else None
                        if sr is not None:
                            stats["strike_rate"] = sr
                        if "not out" in row[2].casefold():
                            stats["not_out"] = True
                    current["batting"][key] = {"name": player, "stats": stats}
            continue
        if "Bowling" in heading and active_innings and innings:
            current = innings[-1]
            for row in table[1:]:
                if len(row) >= 5 and row[1].strip():
                    player = clean_name(row[0])
                    key = norm(player)
                    overs = row[1].strip()
                    current["bowling"][key] = {
                        "name": player,
                        "stats": {
                            "overs": overs,
                            "maidens": number(row[2]) or 0,
                            "runs": number(row[3]) or 0,
                            "wickets": number(row[4]) or 0,
                            "economy": round((number(row[3]) or 0) / (
                                (float(overs.split(".")[0]) * 6 + float(overs.split(".")[1] or 0))
                                / 6
                            ), 2) if re.fullmatch(r"\d+(?:\.\d+)?", overs) and float(overs) > 0 else None,
                        },
                    }
            continue
        # Match details table: labels and values occupy alternating cells.
        for row in table:
            lowered = [cell.casefold() for cell in row]
            if "match date" in lowered:
                idx = lowered.index("match date")
                if idx + 1 < len(row):
                    for fmt in ("%d %b %Y", "%d-%m-%Y"):
                        try:
                            match_date = datetime.strptime(row[idx + 1].strip(), fmt).date().isoformat()
                            break
                        except ValueError:
                            pass
            if "ground" in lowered:
                idx = lowered.index("ground")
                if idx + 1 < len(row):
                    venue = row[idx + 1].strip()

    if not match_date or match_date >= target_date or len(innings) != 2:
        if "bryce jackson" in wanted:
            print(f"PCB parse diagnostic: date={match_date!r} target={target_date!r} innings={len(innings)} teams={[item.get('team') for item in innings]}")
        return {}
    team_names = [entry["team"] for entry in innings]
    if not all(team_names) or norm(team_names[0]) == norm(team_names[1]):
        return {}
    # Infer each player's side from either batting or bowling tables so a
    # bowler who did not bat is still retained as a verified appearance.
    player_teams = {}
    for innings_row in innings:
        batting_team = innings_row["team"]
        bowling_team = next(team for team in team_names if norm(team) != norm(batting_team))
        for key in innings_row["batting"]:
            if key in wanted:
                player_teams.setdefault(key, set()).add(batting_team)
        for key in innings_row["bowling"]:
            if key in wanted:
                player_teams.setdefault(key, set()).add(bowling_team)
    found = {}
    if not player_teams and "bryce jackson" in wanted:
        print(f"PCB parse diagnostic: no target player rows; batting/bowling keys={[(item['team'], list(item['batting']), list(item['bowling'])) for item in innings]}")
    for key, teams in player_teams.items():
        if len(teams) != 1:
            continue
        player_team = next(iter(teams))
        opponent = next(team for team in team_names if norm(team) != norm(player_team))
        batting_stats = {"status": "did_not_bat"}
        bowling_stats = {"status": "did_not_bowl"}
        for innings_row in innings:
            if norm(innings_row["team"]) == norm(player_team) and key in innings_row["batting"]:
                batting_stats = dict(innings_row["batting"][key]["stats"])
            if norm(innings_row["team"]) == norm(opponent) and key in innings_row["bowling"]:
                bowling_stats = dict(innings_row["bowling"][key]["stats"])
        match = re.search(r"/(?:match/|match_detail\.php\?match_id=)(\d+)", url)
        if not match:
            continue
        found[key] = {
            "date": match_date,
            "match_date": match_date,
            "opponent": opponent,
            "competition": "Top End T20 Series",
            "venue": venue,
            "format": "T20",
            "gender": "male",
            "source": url,
            "source_url": url,
            "sources": [url],
            "source_name": "Pakistan Cricket Board official scorecard",
            "match_id": "pcb_top_end_" + match.group(1),
            "batting": batting_stats,
            "bowling": bowling_stats,
        }
    return found


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status) + " for " + url)
        return response.read().decode("utf-8", errors="replace")


def candidate_url_groups():
    """Return each known tournament scorecard ID with both official PCB routes.

    PCB's newer /<tour>/match/<id>.html route can return 403 from hosted runners
    even when the legacy match_detail.php route is indexed and publicly readable.
    Try the legacy route first, then the canonical tournament route.
    """
    groups = []
    for tournament_id, match_ids in TOURNAMENT_MATCH_ID_RANGES.items():
        for match_id in match_ids:
            if tournament_id == 1371:
                canonical = f"{BASE}/pakistan-shaheens-tour-to-australia-202425/match/{match_id}.html"
            else:
                canonical = f"{BASE}/pakistan-shaheens-tour-to-australia-top-end-t20-series-202526/match/{match_id}.html"
            groups.append((str(match_id), [
                f"{BASE}/match_detail.php?match_id={match_id}",
                canonical,
            ]))
    return groups


def candidate_urls():
    """Flattened official route list, retained for compatibility with tests/tools."""
    return [url for _, routes in candidate_url_groups() for url in routes]


def merge_player(player, incoming):
    """Merge PCB rows without separating a match ID from its own evidence."""
    rows = list(player.get("recent_matches") or [])
    by_key = {
        (str(row.get("date") or ""), norm(row.get("opponent")), str(row.get("format") or "").upper()): row
        for row in rows
    }
    player_name = str(player.get("name") or "")
    for fresh in incoming:
        key = (str(fresh.get("date") or ""), norm(fresh.get("opponent")), str(fresh.get("format") or "").upper())
        old = by_key.get(key)
        if old is None:
            by_key[key] = fresh
            continue
        old_player = old.get("player_name") or (old.get("verification") or {}).get("player_name") or player_name
        fresh_player = fresh.get("player_name") or (fresh.get("verification") or {}).get("player_name") or player_name
        old_valid = bool(old.get("verification")) and verify_record(old, old_player)[0]
        fresh_valid = bool(fresh.get("verification")) and verify_record(fresh, fresh_player)[0]
        if fresh_valid and not old_valid:
            for field in (
                "match_id", "player_name", "source", "source_url", "source_name",
                "source_match_id", "content_sha256", "fetched_at", "match_date",
                "verification",
            ):
                if fresh.get(field) not in (None, ""):
                    old[field] = fresh[field]
        sources = old.setdefault("sources", [])
        for source in (old.get("source"), old.get("source_url"), fresh.get("source"), fresh.get("source_url")):
            if source and source not in sources:
                sources.append(source)
        for field in ("competition", "venue", "format", "gender", "result"):
            if not old.get(field) and fresh.get(field):
                old[field] = fresh[field]
        for field in ("batting", "bowling"):
            current = dict(old.get(field) or {})
            new = fresh.get(field) or {}
            if current.get("status") and new and not new.get("status"):
                current = dict(new)
            else:
                for stat, value in new.items():
                    if value not in (None, "") and current.get(stat) in (None, ""):
                        current[stat] = value
            old[field] = current
    player["recent_matches"] = sorted(
        by_key.values(), key=lambda row: str(row.get("date") or ""), reverse=True
    )


def main():
    if not DATA.exists():
        raise SystemExit("data/research.json is missing.")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    if not is_t20_fixture_format(target.get("format")):
        print("PCB Top End T20 supplement skipped: target is not men's T20/T20I.")
        return 0
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        raise SystemExit("Target fixture date is invalid.")
    players = {}
    for team in data.get("teams", [])[:2]:
        for player in team.get("players", []):
            if player.get("name"):
                players.setdefault(norm(player["name"]), player)
    if not players:
        raise SystemExit("No published squad players were found.")
    wanted = set(players)
    found = {key: [] for key in wanted}
    failures = []
    checked_urls = 0
    successful_scorecards = set()
    route_attempts = 0
    for match_id, routes in candidate_url_groups():
        route_errors = []
        for url in routes:
            route_attempts += 1
            try:
                html = fetch(url)
                # Reject non-Top-End or wrong-format pages even if a guessed ID resolves.
                if "Top End T20" not in html:
                    route_errors.append(url + ": page is not labelled Top End T20")
                    continue
                checked_urls += 1
                successful_scorecards.add(match_id)
                raw_bytes = html.encode("utf-8") if isinstance(html, str) else bytes(html)
                fetched_at = datetime.now(timezone.utc).isoformat()
                for key, record in parse_scorecard(html, url, wanted, target_date).items():
                    player_name = str(players[key].get("name") or key)
                    record["player_name"] = player_name
                    record["match_date"] = record["date"]
                    record["fetched_at"] = fetched_at
                    record["content_sha256"] = hashlib.sha256(raw_bytes).hexdigest()
                    record["verification"] = build_verification(
                        "pcb", url, raw_bytes, fetched_at, record, player_name,
                    )
                    valid, reason = verify_record(record, player_name)
                    if valid:
                        found[key].append(record)
                    else:
                        failures.append(f"match {match_id}: {player_name} evidence rejected: {reason}")
                break
            except Exception as exc:
                route_errors.append(url + ": " + str(exc)[:120])
        if match_id not in successful_scorecards:
            failures.append("match " + match_id + ": " + " | ".join(route_errors))
    counts = {}
    for key, player in players.items():
        merge_player(player, sorted(found[key], key=lambda row: row["date"], reverse=True))
        counts[player["name"]] = sum(
            1 for row in player.get("recent_matches", [])
            if verify_record(
                row,
                row.get("player_name") or (row.get("verification") or {}).get("player_name") or player["name"],
            )[0]
            and (
                "pcb.com.pk" in str(row.get("source") or "")
                or any("pcb.com.pk" in str(src) for src in row.get("sources") or [])
            )
        )
        # A provider is a checked source only when at least one official
        # Top End scorecard was actually retrieved. HTTP 403/404 attempts
        # must never be counted as a successful career-coverage audit.
        if checked_urls:
            sources = list(player.get("history_sources_checked") or [])
            label = "Pakistan Cricket Board Top End T20 official scorecards (2024-2025)"
            if label not in sources:
                sources.append(label)
            player["history_sources_checked"] = sources
            player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    checked = datetime.now(timezone.utc).isoformat()
    data["pcb_top_end_history_checked_at"] = checked
    data["pcb_top_end_history_version"] = 1
    data["pcb_top_end_history_target_key"] = "|".join(
        str(target.get(key) or "") for key in ("team_1", "team_2", "date")
    )
    data.setdefault("sections_refresh_source", {})["pcb_top_end_player_history"] = {
        "provider": "Pakistan Cricket Board official scorecards",
        "tournament_ids": [1371, 1412],
        "candidate_scorecards": sum(len(ids) for ids in TOURNAMENT_MATCH_ID_RANGES.values()),
        "routes_attempted": route_attempts,
        "top_end_scorecards_checked": checked_urls,
        "unique_scorecards_retrieved": len(successful_scorecards),
        "scorecards_failed": len(failures),
        "source_access_status": (
            "complete" if len(successful_scorecards) == sum(len(ids) for ids in TOURNAMENT_MATCH_ID_RANGES.values())
            else "partial" if successful_scorecards
            else "blocked_or_unavailable"
        ),
        "scorecard_url_patterns": [
            BASE + "/match_detail.php?match_id={match_id}",
            BASE + "/<official-tournament-slug>/match/{match_id}.html",
        ],
        "failure_examples": failures[:8],
        "checked_at": checked,
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, count in counts.items():
        print(f"{name}: {count} PCB Top End records in retained history")
    print(f"PCB Top End scorecards checked: {len(successful_scorecards)}/{sum(len(ids) for ids in TOURNAMENT_MATCH_ID_RANGES.values())}; routes attempted: {route_attempts}; failures: {len(failures)}")
    if failures:
        print("PCB fetch failures: " + "; ".join(failures[:8]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
