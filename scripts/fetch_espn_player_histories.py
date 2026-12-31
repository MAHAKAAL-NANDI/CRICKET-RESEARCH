#!/usr/bin/env python3
"""Collect ESPNcricinfo profile-match summaries as diagnostics only.

Profile tables expose abbreviated match summaries, not independently validated
full scorecards. Rows are retained under espn_profile_summary_diagnostics and
must not be counted in recent_matches or the ten-record readiness gate.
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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
SOURCE_LABEL = "ESPNcricinfo player match-history and scorecard links"
from scripts.espn_profile_registry import PROFILE_IDS, norm
from scripts.history_provenance import is_complete_history_provenance
from scripts.espn_failure_diagnostics import build_espn_failure_view, PROFILE_FAILURES_KEY


FORMAT_ALIASES = {
    "FC": "TEST", "TEST": "TEST", "TEST #": "TEST",
    "LIST A": "ODI", "ODI": "ODI", "YODI": "ODI",
    "T20": "T20", "T20I": "T20I",
    # ESPNcricinfo uses OTHERT20 for domestic/other men's T20 competitions
    # such as the Top End T20. These are still T20-family appearances.
    "OTHERT20": "T20", "OTHER T20": "T20",
    "YTEST": "TEST",
}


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
    required = {"match", "bat", "date", "ground", "format"}
    for table in parser.tables:
        for index, row in enumerate(table):
            headers = [norm(cell.get("value")) for cell in row]
            # ESPN omits the bowling column entirely for players with no
            # bowling entries. Other pages label that column "Wkt" instead
            # of "Bowl". Accept both observed live layouts.
            if len(headers) not in (5, 6) or not required.issubset(set(headers)):
                continue
            if headers[0] != "match" or headers[1] != "bat":
                continue
            bowling_index = next((i for i, value in enumerate(headers)
                                  if value in {"bowl", "wkt"}), None)
            if len(headers) == 6 and bowling_index is None:
                continue
            if len(headers) == 5 and bowling_index is not None:
                continue
            positions = {name: headers.index(name) for name in required}
            result = []
            for cells in table[index + 1:]:
                if len(cells) < len(headers):
                    continue
                result.append({
                    "match": cells[positions["match"]].get("value", ""),
                    "scorecard_url": cells[positions["match"]].get("href", ""),
                    "bat": cells[positions["bat"]].get("value", ""),
                    "bowl": cells[bowling_index].get("value", "") if bowling_index is not None else "",
                    "date": cells[positions["date"]].get("value", ""),
                    "ground": cells[positions["ground"]].get("value", ""),
                    "format": cells[positions["format"]].get("value", ""),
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
    # Profile tables are diagnostic summaries, not retrieved scorecards; do not
    # stamp them with a scorecard retrieval timestamp or provenance fields.
    return {
        "date": date,
        "match_date": date,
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
    original_payload = json.dumps(data, sort_keys=True, ensure_ascii=False)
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
            # Use one canonical provider host. Never rotate hostnames after an
            # authentication/authorization denial; a 401/403 is a provider block.
            profile_url = f"https://www.espncricinfo.com{profile_path}"
            try:
                rows = rows_from_html(fetch(profile_url))
                if not rows:
                    last_error = RuntimeError("profile page returned no parseable match-history rows")
            except Exception as exc:
                code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
                if code in (401, 403):
                    last_error = RuntimeError(f"BLOCKED_PROVIDER: ESPNcricinfo HTTP {code}; host fallback is disabled.")
                else:
                    last_error = exc
            if not rows:
                failures += 1
                failure_map = data.setdefault(PROFILE_FAILURES_KEY, {})
                failure_map[name] = str(last_error or "profile page returned no parseable match-history rows")[:300]
                print(f"ESPNcricinfo history unavailable for {name}: {str(last_error)[:180]}")
                continue
            failure_map = data.setdefault(PROFILE_FAILURES_KEY, {})
            failure_map.pop(name, None)
            # Profile match-history tables are summaries, not fetched/validated full scorecards.
            # Retain extracted rows for diagnosis only; they must never enter recent_matches
            # or count toward the ten-scorecard readiness gate.
            fresh = []
            for row in rows:
                record = to_record(row, target_date, name, player_id, target_gender)
                if record:
                    diagnostic = dict(record)
                    for field in (
                        "match_id", "source", "source_url", "source_name", "fetched_at",
                        "retrieved_at", "content_sha256", "sources",
                    ):
                        diagnostic.pop(field, None)
                    diagnostic["profile_id"] = str(player_id)
                    diagnostic["identity_status"] = "name_match_only_unverified"
                    diagnostic["verification_status"] = "unverified_profile_summary"
                    diagnostic["verification_note"] = (
                        "Abbreviated profile row only; no independent identity corroboration "
                        "or fetched and validated full scorecard."
                    )
                    fresh.append(diagnostic)
            player["espn_profile_summary_diagnostics"] = fresh
            retained_count = sum(
                1 for record in existing
                if is_complete_history_provenance(record)
                and str(record.get("opponent") or "").strip()
                and isinstance(record.get("batting"), dict) and bool(record.get("batting"))
                and isinstance(record.get("bowling"), dict) and bool(record.get("bowling"))
            )
            changed += 1
            if retained_count < 10:
                failures += 1
            print(f"{name}: ESPNcricinfo profile summary produced {len(fresh)} diagnostic rows; "
                  f"existing verified history retained at {retained_count}/10. Summary rows do not count.")
    print(f"ESPNcricinfo history supplement updated {changed} players; unresolved players: {failures}.")
    data["espncricinfo_direct_failures"] = build_espn_failure_view(data)
    # Persist only real diagnostic/failure-map changes; avoid rewriting the
    # research snapshot on a no-op collector run.
    if json.dumps(data, sort_keys=True, ensure_ascii=False) != original_payload:
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("ESPNcricinfo player-history supplement failed safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
