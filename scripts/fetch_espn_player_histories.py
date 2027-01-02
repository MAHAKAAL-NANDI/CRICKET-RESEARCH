#!/usr/bin/env python3
"""Supplement incomplete squad histories from ESPNcricinfo's player match-history tables.

The player table links to individual scorecards and exposes match date, format,
ground, batting summary and bowling figures. The collector never fabricates
balls/overs that the profile table does not publish, and only accepts exact
player-profile IDs maintained in the verified registry below.
"""
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
SOURCE_LABEL = "ESPNcricinfo player match-history and scorecard links"
PROFILE_IDS = {
    # Current BBL|16 published squads; ESPNcricinfo profile IDs verified by
    # exact player-name search and profile-page identity.
    "hugoburdon": ("1292752", "hugo-burdon"),
    "matthewgilkes": ("1081730", "matthew-gilkes"),
    "albertesterhuysen": ("1499151", "albert-esterhuysen"),
    "willmalajczuk": ("1503855", "will-malajczuk"),
    # Verified ESPNcricinfo profile ID; Google search is not required for this player.
    "calvinharrison": ("859899", "calvin-harrison"),
    "joelcurtis": ("1334874", "joel-curtis"),
    "reileymark": ("1446917", "reiley-mark"),
    "aidanoconnor": ("1415033", "aidan-o-connor"),
    "harrydixon": ("1357423", "harry-dixon"),
    "samelliott": ("1219974", "sam-elliott"),
    "matthennig": ("1446921", "matt-hennig"),
    "callumstow": ("1446918", "callum-stow"),
    "rileykingsell": ("1451790", "riley-kingsell"),
    "brycejackson": ("1337529", "bryce-jackson"),
    "fergusoneill": ("1304286", "fergus-o-neill"),
    "coreyrocchiccioli": ("1205981", "corey-rocchiccioli"),
    "jakescott": ("1512023", "jake-scott"),
    "lachlanhearne": ("1170468", "lachlan-hearne"),
    "callumvidler": ("1357426", "callum-vidler"),
    "olipatterson": ("1451793", "oli-patterson"),
    "thomasbalkin": ("1356604", "thomas-balkin"),
    # Verified ESPNcricinfo profile identities for the current Strikers/Stars squads.
    "tomstraker": ("1356606", "tom-straker"),
    "matthewspoors": ("1062334", "matthew-spoors"),
    "mitchperry": ("1088619", "mitchell-perry"),
    # Verified BBL|16 Melbourne Stars published-squad player identities.
    "austinanlezark": ("1357425", "austin-anlezark"),
    "liamblackford": ("1295849", "liam-blackford"),
}
FORMAT_ALIASES = {
    # Keep competition formats distinct: First Class is not necessarily Test,
    # and List A is not necessarily ODI. The raw label is normalized only
    # when the source explicitly identifies the format.
    "FC": "FC", "FIRST CLASS": "FC", "FIRST-CLASS": "FC",
    "SHEFFIELD SHIELD": "FC",
    "TEST": "TEST", "TEST #": "TEST", "YTEST": "TEST", "YOUTH TEST": "TEST",
    "LIST A": "LIST A", "ONE DAY CUP": "LIST A",
    "ODI": "ODI", "YODI": "ODI", "ONE DAY INTERNATIONAL": "ODI",
    "T10": "T10",
    "T20": "T20", "T20I": "T20I",
    # ESPNcricinfo uses OTHERT20 for domestic/other men's T20 competitions
    # such as the Top End T20. These are still T20-family appearances.
    "OTHERT20": "T20", "OTHER T20": "T20",
}


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def is_t20_fixture_format(value):
    """Accept T20 fixture labels with explicit men's/women's prefixes."""
    normalized = str(value or "").strip().upper().replace("’", "'")
    normalized = re.sub(r"^(?:MEN'?S?|WOMEN'?S?|MALE|FEMALE)\s+", "", normalized)
    compact = re.sub(r"[^A-Z0-9]", "", normalized)
    return compact.startswith(("T20", "IT20"))


class MatchTableParser(HTMLParser):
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
            self.cell = {"text": [], "href": ""}
        elif tag == "a" and self.cell is not None:
            self.cell["href"] = self.cell.get("href") or (attrs.get("href") or "")

    def handle_data(self, data):
        if self.cell is not None and data.strip():
            self.cell["text"].append(data.strip())

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.cell["value"] = " ".join(self.cell.pop("text"))
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            if self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def fetch(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-AU,en;q=0.9",
    })
    with urllib.request.urlopen(request, timeout=35) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status) + " for " + url)
        return response.read().decode("utf-8", errors="replace")


def date_iso(value):
    for fmt in ("%d-%b-%Y", "%d-%b-%y"):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse_innings_scores(value):
    parts = [p.strip() for p in re.split(r"\s*&\s*", str(value or ""))]
    if not parts or all(p in {"", "--", "-", "DNB"} for p in parts):
        return None
    scores = []
    for part in parts:
        match = re.match(r"^(\d+)", part)
        if match:
            scores.append(int(match.group(1)))
    return scores or None


def parse_bowling(value):
    parts = [p.strip() for p in re.split(r"\s*&\s*", str(value or ""))]
    if not parts or all(p in {"", "--", "-", "DNB"} for p in parts):
        return None
    figures = []
    for part in parts:
        match = re.match(r"^(\d+)\s*[/\-]\s*(\d+)$", part)
        if match:
            figures.append({"wickets": int(match.group(1)), "runs": int(match.group(2))})
    return figures or None


def rows_from_html(html):
    parser = MatchTableParser()
    parser.feed(html)
    expected = ["match", "bat", "bowl", "date", "ground", "format"]
    # Cricinfo has deployed both legacy "Bowl" and current "Wkt" headings.
    # The position of the field remains the third column; accept either label.
    expected_wkt = ["match", "bat", "wkt", "date", "ground", "format"]
    for table in parser.tables:
        for index, row in enumerate(table):
            header = [norm(cell.get("value")) for cell in row]
            if header[:6] not in (expected, expected_wkt):
                continue
            result = []
            for cells in table[index + 1:]:
                if len(cells) < 6:
                    continue
                result.append({
                    "match": cells[0].get("value", ""),
                    "scorecard_url": cells[0].get("href", ""),
                    "bat": cells[1].get("value", ""),
                    "bowl": cells[2].get("value", ""),
                    "date": cells[3].get("value", ""),
                    "ground": cells[4].get("value", ""),
                    "format": cells[5].get("value", ""),
                })
            return result
    return []


def to_record(row, target_date, player_name, player_id, target_gender="male"):
    date = date_iso(row.get("date"))
    if not date or date >= target_date:
        return None
    url = str(row.get("scorecard_url") or "").strip()
    if not re.match(r"^https://(?:www\.)?(?:espn)?cricinfo\.com/", url, re.I) or "/full-scorecard" not in url:
        return None
    match = re.search(r"/scorecard/(\d+)(?:/|$)", url)
    if not match:
        match = re.search(r"-(\d+)/full-scorecard", url)
    if not match:
        return None
    raw_format = " ".join(str(row.get("format") or "").upper().split())
    fmt = FORMAT_ALIASES.get(raw_format)
    if not fmt and raw_format.startswith("TEST"):
        fmt = "TEST"
    if not fmt and raw_format.startswith("YTEST"):
        fmt = "TEST"
    if not fmt and raw_format.startswith("YODI"):
        fmt = "ODI"
    if not fmt:
        return None

    bat_scores = parse_innings_scores(row.get("bat"))
    bowl_figures = parse_bowling(row.get("bowl"))
    # A profile match row is evidence of an appearance even when the player
    # neither batted nor bowled. Preserve explicit did-not-bat/did-not-bowl
    # statuses rather than silently dropping that appearance from coverage.
    batting = ({"runs": sum(bat_scores), "innings_scores": bat_scores,
                "status": "balls_not_reported"} if bat_scores is not None
               else {"status": "did_not_bat"})
    bowling = ({"wickets": sum(x["wickets"] for x in bowl_figures),
                "runs": sum(x["runs"] for x in bowl_figures),
                "innings_figures": bowl_figures, "status": "overs_not_reported"}
               if bowl_figures is not None else {"status": "did_not_bowl"})
    fetched_at = datetime.now(timezone.utc).isoformat()
    return {
        "date": date,
        "match_date": date,
        "fetched_at": fetched_at,
        "opponent": str(row.get("match") or "").strip(),
        "competition": "ESPNcricinfo player match history",
        "venue": str(row.get("ground") or "").strip(),
        "format": fmt,
        "gender": target_gender,
        "source": url,
        "source_url": url,
        "source_name": "ESPNcricinfo scorecard",
        "match_id": "espn_scorecard:" + match.group(1),
        "player_profile": f"https://www.espncricinfo.com/ci/content/player/{player_id}.html",
        "batting": batting,
        "bowling": bowling,
        "sources": [url],
    }


def record_key(record):
    return (str(record.get("date") or ""), norm(record.get("opponent")),
            str(record.get("format") or "").upper())


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    if not is_t20_fixture_format(target.get("format")):
        print("ESPNcricinfo history supplement skipped: target is not T20-family.")
        return 0
    target_gender = str(target.get("gender") or "").casefold()
    if target_gender not in {"male", "female"}:
        labels = " ".join(str(target.get(k) or "") for k in ("team_1", "team_2", "competition")).casefold()
        target_gender = "female" if "women" in labels or "female" in labels else "male"
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("ESPNcricinfo history supplement skipped: invalid target date.")
        return 0

    changed = 0
    failures = 0
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            profile = PROFILE_IDS.get(norm(name))
            existing = player.get("recent_matches") or []
            if not name or not profile:
                continue
            player_id, slug = profile
            profile_path = f"/cricketers/{slug}-{player_id}/matches"
            rows = []
            last_error = None
            # ESPN's legacy hostname can return 403 from hosted CI runners.
            # The canonical Cricinfo host serves the same profile/match-history
            # page and is tried first, with ESPN's hostname as a fallback.
            for host in ("www.cricinfo.com", "www.espncricinfo.com", "espncricinfo.com"):
                profile_url = f"https://{host}{profile_path}"
                try:
                    rows = rows_from_html(fetch(profile_url))
                    if rows:
                        break
                    last_error = RuntimeError("profile page returned no parseable match-history rows")
                except Exception as exc:
                    last_error = exc
            if not rows:
                failures += 1
                failure_map = data.setdefault("espncricinfo_direct_failures", {})
                failure_map[name] = str(last_error or "profile page returned no parseable match-history rows")[:300]
                print(f"ESPNcricinfo history unavailable for {name}: {str(last_error)[:180]}")
                continue
            failure_map = data.setdefault("espncricinfo_direct_failures", {})
            failure_map.pop(name, None)
            fresh = []
            for row in rows:
                record = to_record(row, target_date, name, player_id, target_gender)
                if record:
                    fresh.append(record)
            merged = {}
            for record in fresh + existing:
                key = record_key(record)
                if key not in merged or record in existing:
                    merged[key] = record
            ordered = sorted(merged.values(), key=lambda r: str(r.get("date") or ""), reverse=True)[:10]
            if len(ordered) == len(existing) and {record_key(x) for x in ordered} == {record_key(x) for x in existing}:
                if len(ordered) < 10:
                    failures += 1
                continue
            player["recent_matches"] = ordered
            player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
            sources = list(player.get("history_sources_checked") or [])
            if SOURCE_LABEL not in sources:
                sources.append(SOURCE_LABEL)
            player["history_sources_checked"] = sources
            player["history_required_records"] = 10
            player["history_verified_records"] = len(ordered)
            player["history_status"] = ("complete_last_10" if len(ordered) >= 10 else
                                        "partial_verified_history" if ordered else
                                        "no_verified_records_in_checked_sources")
            player["history_coverage_note"] = (
                f"{len(ordered)} verified scorecards retained; profile summaries do not expose balls or overs for every match."
                if len(ordered) < 10 else
                "Latest ten verified scorecards; profile summary may omit balls/overs."
            )
            changed += 1
            print(f"{name}: ESPNcricinfo supplied {len(fresh)} rows; retained {len(ordered)}/10 verified records.")
            if len(ordered) < 10:
                failures += 1
    print(f"ESPNcricinfo history supplement updated {changed} players; unresolved players: {failures}.")
    if changed:
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("ESPNcricinfo player-history supplement failed safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
