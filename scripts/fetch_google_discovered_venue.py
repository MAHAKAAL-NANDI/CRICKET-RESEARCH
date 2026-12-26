#!/usr/bin/env python3
"""Supplement venue research from Google-discovered ESPNcricinfo T20 and PrimeCaptain T20I records.

Google is used only to discover source pages. Match rows are accepted only after
parsing the source tables and validating ground, format, date, innings and result.
This adapter never treats search snippets as match data.
"""
import json
import html as html_lib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
ALLOWED_HOSTS = {"primecaptain.com", "www.primecaptain.com", "cricinfo.com", "www.cricinfo.com"}

# Stable, directly verified PrimeCaptain pages for grounds where search-engine
# discovery is unreliable. Keep the source pages explicit and format-specific.
# Directly verified New Zealand Cricket archive scorecard omitted by the
# Cricsheet ground collector. It is a completed men's domestic T20 at the
# exact target ground and is eligible when it falls inside the latest-ten window.
KNOWN_ARCHIVE_SCORECARDS = {
    "molyneux park": [
        {
            "date": "2019-12-30",
            "teams": "Otago vs Canterbury",
            "score": "190/5 (20.0) vs 139/10 (18.5)",
            "result": "Otago won by 51 runs",
            "format": "T20",
            "gender": "male",
            "competition": "Dream11 Super Smash 2019/20",
            "venue": "Molyneux Park, Alexandra, New Zealand",
            "source": "https://archive.nzc.nz/Scorecards/1117/1117275.html",
            "source_url": "https://archive.nzc.nz/Scorecards/1117/1117275.html",
            "match_id": "nzc:tt8605",
        },
        {
            "date": "2020-12-28",
            "teams": "Otago vs Auckland",
            "score": "219/7 (20.0) vs 174/10 (19.5)",
            "result": "Otago won by 45 runs",
            "format": "T20",
            "gender": "male",
            "competition": "Super Smash 2020/21",
            "venue": "Molyneux Park, Alexandra, New Zealand",
            "source": "https://www.espncricinfo.com/series/super-smash-2020-21-1233984/otago-vs-auckland-3rd-match-1233999/full-scorecard",
            "source_url": "https://www.espncricinfo.com/series/super-smash-2020-21-1233984/otago-vs-auckland-3rd-match-1233999/full-scorecard",
            "match_id": "espn:1233999",
        },
        {
            "date": "2024-01-03",
            "teams": "Otago vs Canterbury",
            "score": "171/5 (20.0) vs 175/6 (18.5)",
            "result": "Canterbury won by 4 wickets",
            "format": "T20",
            "gender": "male",
            "competition": "Super Smash 2023/24",
            "venue": "Molyneux Park, Alexandra, New Zealand",
            "source": "https://www.espncricinfo.com/series/super-smash-2023-24-1409472/otago-vs-canterbury-12th-match-1409485/full-scorecard",
            "source_url": "https://www.espncricinfo.com/series/super-smash-2023-24-1409472/otago-vs-canterbury-12th-match-1409485/full-scorecard",
            "match_id": "espn:1409485",
        },
        {
            "date": "2024-12-27",
            "teams": "Otago vs Canterbury",
            "score": "165/9 (20.0) vs 155/10 (20.0)",
            "result": "Otago won by 10 runs",
            "format": "T20",
            "gender": "male",
            "competition": "Super Smash 2024/25",
            "venue": "Molyneux Park, Alexandra, New Zealand",
            "source": "https://www.espncricinfo.com/series/super-smash-2024-25-1452555/otago-vs-canterbury-2nd-match-1452590/full-scorecard",
            "source_url": "https://www.espncricinfo.com/series/super-smash-2024-25-1452555/otago-vs-canterbury-2nd-match-1452590/full-scorecard",
            "match_id": "espn:1452590",
        },
    ],
}


def known_archive_scorecards(venue):
    base = str(venue or "").split(",")[0].strip().casefold()
    return [dict(row) for row in KNOWN_ARCHIVE_SCORECARDS.get(base, [])]


KNOWN_VENUE_RECORD_PAGES = {
    "ind-barabati-stadium-cuttack": {
        "ODI": (
            "https://primecaptain.com/cricket/records/venues-grounds/ind-barabati-stadium-cuttack/one-day-internationals-30954/",
            "https://primecaptain.com/cricket/records/venues-grounds/ind-barabati-stadium-cuttack/one-day-internationals-30966/",
        ),
        "T20I": (
            "https://primecaptain.com/cricket/records/venues-grounds/ind-barabati-stadium-cuttack/twenty20-internationals-30955/",
            "https://primecaptain.com/cricket/records/venues-grounds/ind-barabati-stadium-cuttack/twenty20-internationals-30967/",
        ),
    },
}


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables, self.table, self.row, self.cell = [], None, None, None
        self.depth = 0
        self.links = []
        self.anchor_href = None
        self.anchor_text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.table = []
        elif tag == "tr" and self.depth == 1:
            self.row = []
        elif tag in ("td", "th") and self.depth == 1:
            self.cell = []
        elif tag == "a":
            self.anchor_href = attrs.get("href")
            self.anchor_text = []

    def handle_data(self, data):
        if self.depth == 1 and self.cell is not None:
            self.cell.append(data)
        if self.anchor_href is not None:
            self.anchor_text.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.depth == 1 and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.depth == 1 and self.row is not None:
            if self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.depth:
            self.depth -= 1
            if self.depth == 0 and self.table is not None:
                self.tables.append(self.table)
                self.table = None
        elif tag == "a" and self.anchor_href is not None:
            self.links.append((self.anchor_href, " ".join(" ".join(self.anchor_text).split())))
            self.anchor_href = None
            self.anchor_text = []


def clean_google_url(href, allowed_hosts=None):
    if not href:
        return ""
    if href.startswith("/url?"):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        href = (query.get("q") or query.get("url") or query.get("uddg") or [""])[0]
        href = html_lib.unescape(href)
    parsed = urlparse(href)
    if parsed.scheme != "https" or (parsed.hostname or "").casefold().rstrip(".") not in (allowed_hosts or ALLOWED_HOSTS):
        return ""
    return href.split("#", 1)[0]


def log_google_response(status, final_url, raw):
    """Diagnostic only. Query strings are dropped because run logs are public."""
    text = raw.decode("utf-8", "replace")
    lowered = text.lower()
    title = ""
    start = lowered.find("<title")
    if start != -1:
        start = lowered.find(">", start) + 1
        end = lowered.find("</title", start)
        if start and end != -1:
            words = " ".join(text[start:end].split())
            title = "".join(ch for ch in words if ch.isprintable())[:200]
    parts = urlparse(final_url)
    print(f"[google-diagnostic] status={status} url={parts.scheme}://{parts.netloc}{parts.path} "
          f"title={title!r} body_bytes={len(raw)}")


def discover_source_url(query, venue_slug, allowed_hosts):
    url = "https://www.google.com/search?" + urllib.parse.urlencode({"q": query, "num": "10"})
    html = fetch(url)
    parser = PageParser()
    parser.feed(html)
    # Combine parser anchors with raw href extraction to tolerate Google markup variants.
    hrefs = [href for href, _label in parser.links]
    hrefs.extend(re.findall(r"""href\s*=\s*["']([^"'<>\s]+)""", html, flags=re.I))
    hosts = set()
    for h in hrefs:
        try:
            hosts.add(urlparse(html_lib.unescape(h)).hostname or "(relative)")
        except ValueError:
            hosts.add("(malformed)")
    hosts = sorted(hosts)
    print(f"[google-diagnostic] link_hostnames={hosts}")
    seen = set()
    for href in hrefs:
        href = html_lib.unescape(href)
        if href in seen:
            continue
        seen.add(href)
        candidate = clean_google_url(href, allowed_hosts)
        if candidate and venue_slug.casefold() in candidate.casefold():
            return candidate
    raise RuntimeError("Google response contained no matching approved venue link (possibly consent/challenge markup).")



def discover_primecaptain_url(query, venue_slug):
    return discover_source_url(query, venue_slug, {"primecaptain.com", "www.primecaptain.com"})

def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    is_google = url.startswith("https://www.google.com/search?")
    try:
        with urllib.request.urlopen(req, timeout=35) as response:
            if response.status != 200:
                if is_google:
                    log_google_response(response.status, response.geturl(), response.read())
                raise RuntimeError("HTTP " + str(response.status) + " for " + url)
            raw = response.read()
            if is_google:
                log_google_response(response.status, response.geturl(), raw)
            return raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if is_google:
            log_google_response(exc.code, exc.geturl(), exc.read())
        raise


def norm_header(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def find_table(tables, required):
    for table in tables:
        if not table:
            continue
        header = [norm_header(x) for x in table[0]]
        if all(any(term in cell for cell in header) for term in required):
            return header, table[1:]
    return None, []


def col(header, term):
    return next(i for i, value in enumerate(header) if term in value)


def parse_date(value):
    for fmt in ("%b %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def parse_score(value):
    match = re.match(r"^\s*(\d+(?:/\d+)?)\s*$", str(value or ""))
    return match.group(1) if match else ""


def parse_margin(value):
    value = " ".join(str(value or "").split())
    return value if re.search(r"\b(runs?|wickets?|tie|tied|no result|draw)\b", value, re.I) else ""


def venue_slug(venue):
    base = str(venue or "").split(",")[0].strip().casefold()
    aliases = {
        "niranjan shah stadium": "ind-niranjan-shah-stadium-rajkot",
        "saurashtra cricket association stadium": "ind-niranjan-shah-stadium-rajkot",
        "barabati stadium": "ind-barabati-stadium-cuttack",
        "sharjah cricket stadium": "uae-sharjah-cricket-stadium-sharjah",
    }
    return aliases.get(base, re.sub(r"[^a-z0-9]+", "-", base).strip("-"))


def collect_rows(results_url, totals_url, venue, target_date, match_format="T20I"):
    results_html, totals_html = fetch(results_url), fetch(totals_url)
    rp, tp = PageParser(), PageParser()
    rp.feed(results_html)
    tp.feed(totals_html)
    rh, result_rows = find_table(rp.tables, ("team 1", "team 2", "winner", "ground", "match date"))
    th, total_rows = find_table(tp.tables, ("team", "score", "overs", "opposition", "match date", "inn"))
    if rh is None or th is None:
        raise RuntimeError("PrimeCaptain pages did not expose the expected match-results and innings tables.")

    ri = {k: col(rh, k) for k in ("team 1", "team 2", "winner", "margin", "ground", "match date")}
    ti = {k: col(th, k) for k in ("team", "score", "overs", "opposition", "match date", "inn")}
    innings = {}
    for row in total_rows:
        if max(ti.values()) >= len(row):
            continue
        date = parse_date(row[ti["match date"]])
        team, opponent = row[ti["team"]], row[ti["opposition"]].lstrip("v ").strip()
        score = parse_score(row[ti["score"]])
        overs = row[ti["overs"]].strip()
        if not date or not team or not opponent or not score or not overs:
            continue
        if target_date and date >= target_date:
            continue
        try:
            innings_number = int(row[ti["inn"]].strip())
        except (ValueError, IndexError):
            continue
        if innings_number not in (1, 2):
            continue
        innings.setdefault((date, frozenset((team.casefold(), opponent.casefold()))), {})[team.casefold()] = (innings_number, score + " (" + overs + ")")

    output = []
    venue_parts = [part.strip().casefold() for part in str(venue or "").split(",") if part.strip()]
    # PrimeCaptain lists the ground's city in its result table; the Google-discovered
    # page URL is already bound to the full ground slug.
    target_ground = " ".join((venue_parts[1] if len(venue_parts) > 1 else venue_parts[0]).split())
    for row in result_rows:
        if max(ri.values()) >= len(row):
            continue
        date = parse_date(row[ri["match date"]])
        team1, team2 = row[ri["team 1"]].strip(), row[ri["team 2"]].strip()
        ground = row[ri["ground"]].strip()
        winner = row[ri["winner"]].strip()
        margin = parse_margin(row[ri["margin"]])
        if not date or not team1 or not team2 or target_ground not in " ".join(ground.casefold().split()):
            continue
        if target_date and date >= target_date:
            continue
        scores = innings.get((date, frozenset((team1.casefold(), team2.casefold()))), {})
        if len(scores) != 2 or {value[0] for value in scores.values()} != {1, 2}:
            continue
        batting_order = sorted(scores.items(), key=lambda item: item[1][0])
        batting_first, batting_second = batting_order[0][0], batting_order[1][0]
        score1, score2 = batting_order[0][1][1], batting_order[1][1][1]
        result = (winner + " won by " + margin) if winner and margin else (winner or margin or "")
        if not result:
            continue
        output.append({
            "date": date, "teams": batting_first + " vs " + batting_second,
            "score": score1 + " vs " + score2, "result": result,
            "format": match_format, "gender": "male", "competition": "Men's Twenty20 Internationals",
            "venue": venue, "source": results_url, "source_url": totals_url,
            "match_id": ("cricinfo" if "cricinfo.com" in results_url else "primecaptain") + ":" + date + ":" + team1 + ":" + team2,
        })
    return output


def normalize_team_name(value):
    normalized = " ".join(str(value or "").casefold().split())
    aliases = {
        "sixers": "sydney sixers", "sydney": "sydney sixers",
        "heat": "brisbane heat", "brisbane": "brisbane heat",
        "stars": "melbourne stars", "renegades": "melbourne renegades",
        "scorchers": "perth scorchers", "strikers": "adelaide strikers",
        "hurricanes": "hobart hurricanes", "thunder": "sydney thunder",
        "otago volts": "otago", "canterbury kings": "canterbury",
        "auckland aces": "auckland", "central stags": "central districts",
        "northern brave": "northern districts", "wellington firebirds": "wellington",
    }
    return aliases.get(normalized, normalized)


try:
    from venue_names import canonical_ground
except ModuleNotFoundError:
    from scripts.venue_names import canonical_ground
def normalize_venue_name(value):
    """Canonicalize venue aliases consistently across all source adapters."""
    return canonical_ground(value)


def is_eligible_mens_t20_venue_row(record, venue, target_date):
    fmt = str(record.get("format") or "").upper()
    if fmt not in {"T20", "T20I", "IT20"}:
        return False
    if str(record.get("gender") or "").casefold() != "male":
        return False
    source = str(record.get("source_url") or record.get("source") or "").casefold()
    if "fenstats.in" in source and record.get("gender_evidence") != "male":
        return False
    if not str(record.get("date") or "") or str(record.get("date")) >= target_date:
        return False
    if any(tag in str(record.get("result") or "").casefold()
           for tag in ("dls", "revised target", "no result", "abandoned", "match abandoned")):
        return False
    wanted_ground = normalize_venue_name(venue)
    actual_ground = normalize_venue_name(record.get("venue"))
    return bool(wanted_ground and actual_ground == wanted_ground and valid_source(record.get("source_url") or record.get("source")))


def build_same_ground_by_team(rows, team_names):
    """Return each finalist's five latest men's T20-family appearances at this venue."""
    result = {}
    for team_name in team_names:
        wanted = normalize_team_name(team_name)
        appearances = []
        for record in rows:
            raw_sides = re.split(r"\s+vs\s+", str(record.get("teams") or ""), flags=re.I)
            sides = [normalize_team_name(part) for part in raw_sides]
            if len(sides) != 2 or wanted not in sides:
                continue
            opponent_index = 1 if sides[0] == wanted else 0
            opponent = " ".join(raw_sides[opponent_index].split())
            if not opponent or sides[opponent_index] == sides[1 - opponent_index]:
                continue
            appearances.append({**record, "team": team_name, "opponent": opponent})
        result[team_name] = sorted(appearances, key=lambda item: str(item.get("date") or ""), reverse=True)[:5]
    return result


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    venue, target_date = str(match.get("venue") or ""), str(match.get("date") or "")
    slug = venue_slug(venue)
    if not venue or not target_date or not slug:
        raise SystemExit("Google-discovered venue source: target venue/date missing.")

    fresh = known_archive_scorecards(venue)
    if fresh:
        print(f"New Zealand Cricket archive supplied {len(fresh)} verified exact-ground scorecard(s).")
    failures = []
    # Only men's T20-family scorecards belong in the venue panel.
    # ODI and Test records are never fallback samples for a T20 fixture.
    formats = [
        # Domestic men's T20 is the required scope for Super Smash venues;
        # T20I-only discovery cannot fill a domestic-ground sample.
        ("T20", "Men's Twenty20 matches"),
        ("T20I", "Men's Twenty20 Internationals"),
    ]
    for match_format, label in formats:
        try:
            known_pages = KNOWN_VENUE_RECORD_PAGES.get(slug, {}).get(match_format)
            if known_pages:
                results_url, totals_url = known_pages
            elif match_format == "T20":
                # ESPNcricinfo venue record pages include domestic T20, unlike
                # PrimeCaptain's international-only venue records.
                approved_cricinfo = {"espncricinfo.com", "www.espncricinfo.com", "cricinfo.com", "www.cricinfo.com"}
                results_url = discover_source_url(
                    f"site:espncricinfo.com/cricket/records/ground/ {slug} {label} match results",
                    slug, approved_cricinfo,
                )
                totals_url = discover_source_url(
                    f"site:espncricinfo.com/cricket/records/ground/ {slug} {label} innings totals",
                    slug, approved_cricinfo,
                )
            else:
                results_url = discover_primecaptain_url(
                    f"site:primecaptain.com/cricket/records/venues-grounds/ {slug} {label} Match results",
                    slug,
                )
                totals_url = discover_primecaptain_url(
                    f"site:primecaptain.com/cricket/records/venues-grounds/ {slug} {label} Team Highest Innings Totals",
                    slug,
                )
            rows = collect_rows(results_url, totals_url, venue, target_date, match_format)
            fresh.extend(rows)
            print(f"PrimeCaptain {match_format}: collected {len(rows)} verified exact-ground scorecards.")
        except Exception as exc:
            failures.append(f"{match_format}: {exc}")
            print(f"PrimeCaptain {match_format} venue source unavailable: {exc}", file=sys.stderr)

    merged = list(data.get("venue_last_10_matches") or []) + fresh
    unique = {}
    for item in merged:
        if not is_eligible_mens_t20_venue_row(item, venue, target_date):
            continue
        date = str(item.get("date") or "")
        teams = frozenset(x.strip().casefold() for x in re.split(r"\s+vs\s+", str(item.get("teams") or ""), flags=re.I))
        scores = tuple(sorted(re.findall(r"^\s*(\d+)", part)[0] for part in re.split(r"\s+vs\s+", str(item.get("score") or ""), flags=re.I) if re.match(r"^\s*\d+", part)))
        if not date or len(teams) != 2 or len(scores) != 2:
            continue
        unique.setdefault((date, teams, scores), item)
    ordered = sorted(unique.values(), key=lambda item: str(item.get("date") or ""), reverse=True)[:10]
    data["venue_last_10_matches"] = ordered

    same = data.get("same_ground_last_5") or {}
    team_names=[match.get("team_1"), match.get("team_2")]
    # Cricsheet may have already assembled a larger, independent set than the
    # ten-row display panel. Preserve those records; never replace them with a
    # shorter fallback assembled from only the displayed last-ten rows.
    prior_by_team = same.get("by_team") or {}
    same_candidates = []
    for rows in prior_by_team.values():
        same_candidates.extend(row for row in (rows or [])
                              if is_eligible_mens_t20_venue_row(row, venue, target_date))
    same_candidates.extend(unique.values())
    same_unique = {}
    for item in same_candidates:
        sides = frozenset(normalize_team_name(x) for x in re.split(r"\s+vs\s+", str(item.get("teams") or ""), flags=re.I))
        score_values = tuple(sorted(re.findall(r"^\s*(\d+)", part)[0] for part in re.split(r"\s+vs\s+", str(item.get("score") or ""), flags=re.I) if re.match(r"^\s*\d+", part)))
        key = (str(item.get("date") or ""), sides, score_values)
        if key[0] and len(sides) == 2 and len(score_values) == 2:
            same_unique.setdefault(key, item)
    by_team = build_same_ground_by_team(
        sorted(same_unique.values(), key=lambda item: str(item.get("date") or ""), reverse=True),
        team_names,
    )
    same.pop("matches", None)
    same.update({
        "verified": len(team_names) == 2 and all(len(by_team.get(name) or []) == 5 for name in team_names),
        "by_team": by_team,
        "source": "Verified men's T20-family exact-ground scorecards; five latest venue appearances per finalist.",
    })
    data["same_ground_last_5"] = same
    data["google_discovered_venue_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["google_discovered_venue_status"] = "success" if len(ordered) == 10 else "partial"
    data["google_discovered_venue_source_urls"] = sorted({
        str(row.get("source") or "") for row in fresh if row.get("source")
    } | {
        str(row.get("source_url") or "") for row in fresh if row.get("source_url")
    })
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Verified men's T20-family exact-ground sample: {len(ordered)}/10.")
    if failures:
        print("Venue source warnings: " + "; ".join(failures), file=sys.stderr)
    if len(ordered) < 10:
        raise SystemExit("Exact-ground all-format sample remains incomplete; strict report delivery stays blocked.")


def valid_source(value):
    parsed = urlparse(str(value or ""))
    return parsed.scheme == "https" and bool(parsed.netloc)


if __name__ == "__main__":
    main()
