#!/usr/bin/env python3
"""Supplement venue research from Google-discovered ESPNcricinfo T20 and PrimeCaptain T20I records.

Google is used only to discover source pages. Match rows are accepted only after
parsing the source tables and validating ground, format, date, innings and result.
This adapter never treats search snippets as match data.
"""
import json
import re
import sys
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
KNOWN_VENUE_RECORD_PAGES = {
    "ind-maharashtra-cricket-association-stadium-pune": {
        "T20I": (
            "https://primecaptain.com/cricket/records/venues-grounds/ind-maharashtra-cricket-association-stadium-pune/twenty20-internationals-52734/",
            "https://primecaptain.com/cricket/records/venues-grounds/ind-maharashtra-cricket-association-stadium-pune/twenty20-internationals-52740/",
        ),
    },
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
        href = (query.get("q") or query.get("url") or [""])[0]
    parsed = urlparse(href)
    if parsed.scheme != "https" or (parsed.hostname or "").casefold().rstrip(".") not in (allowed_hosts or ALLOWED_HOSTS):
        return ""
    return href.split("#", 1)[0]


class DiscoveryError(RuntimeError):
    def __init__(self, status, message, attempts=None):
        super().__init__(message)
        self.status = status
        self.attempts = attempts or []


def _search_attempt(query, venue_slug, allowed_hosts):
    url = "https://www.google.com/search?" + urllib.parse.urlencode({"q": query, "num": "10"})
    html = fetch(url)
    lowered = str(html or "").casefold()
    challenge_terms = ("our systems have detected unusual traffic", "unusual traffic from your computer",
                       "before you continue to google", "consent.google.com", "recaptcha",
                       "g-recaptcha", "captcha")
    if any(term in lowered for term in challenge_terms):
        raise DiscoveryError("blocked_or_challenge", "Google returned consent/CAPTCHA challenge HTML.")
    if not isinstance(html, str) or "<" not in html or not re.search(r"<a\b", html, re.I):
        raise DiscoveryError("blocked_or_challenge", "Google response did not have the expected HTML search-result structure.")
    parser = PageParser()
    parser.feed(html)
    raw_count = len(parser.links)
    domain_links = []
    for href, label in parser.links:
        candidate = clean_google_url(href, allowed_hosts)
        if candidate:
            domain_links.append(candidate)
    page_links = [u for u in domain_links if (
        "/records/ground/" in u.casefold()
        or "/cricket/records/venues-grounds/" in u.casefold()
    )]
    canonical = sorted({u.split("#", 1)[0] for u in page_links
                        if venue_slug.casefold() in u.casefold()})
    counts = {"query": query, "raw_result_count": raw_count,
              "after_domain_filter_count": len(domain_links),
              "after_page_type_filter_count": len(page_links),
              "canonical_url_count": len(canonical)}
    print("Google venue discovery funnel: " + json.dumps(counts, sort_keys=True))
    return canonical, counts


def resolve_discovery_status(canonical_urls, validated_records, blocked_status=""):
    """Discovery succeeds only when canonical URLs and records validated from them exist."""
    if blocked_status:
        return blocked_status
    if not canonical_urls:
        return "empty_discovery"
    if not validated_records:
        return "partial"
    return "success"


def discover_source_url(query, venue_slug, allowed_hosts, alias_query=None, attempts=None):
    attempts = attempts if attempts is not None else []
    queries = [query] + ([alias_query] if alias_query and alias_query != query else [])
    for candidate_query in queries:
        urls, counts = _search_attempt(candidate_query, venue_slug, allowed_hosts)
        attempts.append(counts)
        if urls:
            return urls[0]
    raise DiscoveryError("empty_discovery",
                         "Google returned a valid search response but no canonical venue source URL after fallback.",
                         attempts)



def discover_primecaptain_url(query, venue_slug):
    return discover_source_url(query, venue_slug, {"primecaptain.com", "www.primecaptain.com"})

def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=35) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status) + " for " + url)
        return response.read().decode("utf-8", "replace")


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
        "nwc oval (senwes park / jb marks oval)": "senwes-park-potchefstroom",
        "senwes park": "senwes-park-potchefstroom",
        "jb marks oval": "senwes-park-potchefstroom",
        "maharashtra cricket association stadium": "ind-maharashtra-cricket-association-stadium-pune",
        "niranjan shah stadium": "ind-niranjan-shah-stadium-rajkot",
        "saurashtra cricket association stadium": "ind-niranjan-shah-stadium-rajkot",
        "barabati stadium": "ind-barabati-stadium-cuttack",
        "sharjah cricket stadium": "uae-sharjah-cricket-stadium-sharjah",
    }
    return aliases.get(base, re.sub(r"[^a-z0-9]+", "-", base).strip("-"))


def collect_rows(results_url, totals_url, venue, target_date, match_format="T20I", target_gender="male"):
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
        team_labels = team1 + " " + team2
        has_women_label = bool(re.search(r"\b(women|womens|female|wmn|w)\b", team_labels, re.I))
        if target_gender == "female" and not has_women_label:
            continue
        if target_gender == "male" and has_women_label:
            continue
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
            "format": match_format, "gender": target_gender,
            "competition": ("Women's " if target_gender == "female" else "Men's ") + ("Twenty20 Internationals" if match_format == "T20I" else "Twenty20"),
            "venue": venue, "source": results_url, "source_url": totals_url,
            "match_id": ("cricinfo" if "cricinfo.com" in results_url else "primecaptain") + ":" + date + ":" + team1 + ":" + team2,
            "record_type": "aggregate_venue_summary",
            "source_tier": "venue_aggregate_only",
            "validation_status": "aggregate_summary_not_scorecard_reconciled",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        })
    return output


def normalize_team_name(value):
    normalized = " ".join(str(value or "").casefold().split())
    normalized = re.sub(r"\b(women|woman|womens|men|mens|wmn|w|m)\b", " ", normalized)
    normalized = " ".join(normalized.split())
    aliases = {
        "sixers": "sydney sixers", "sydney": "sydney sixers",
        "heat": "brisbane heat", "brisbane": "brisbane heat",
        "stars": "melbourne stars", "renegades": "melbourne renegades",
        "scorchers": "perth scorchers", "strikers": "adelaide strikers",
        "hurricanes": "hobart hurricanes", "thunder": "sydney thunder",
        "sa": "south africa", "rsa": "south africa", "ind": "india",
        "pak": "pakistan", "sl": "sri lanka",
        "nww north west": "north west", "dw dolphins": "dolphins",
    }
    return aliases.get(normalized, normalized)


try:
    from venue_names import canonical_ground
except ModuleNotFoundError:
    from scripts.venue_names import canonical_ground
def normalize_venue_name(value):
    """Canonicalize venue aliases consistently across all source adapters."""
    return canonical_ground(value)


def fixture_gender(match):
    labels = " ".join(str(match.get(key) or "") for key in ("team_1", "team_2", "team1", "team2"))
    return "female" if re.search(r"\b(women|woman|womens|female|wmn)\b", labels, re.I) else "male"


def is_eligible_t20_venue_row(record, venue, target_date, target_gender="male"):
    fmt = str(record.get("format") or "").upper()
    if fmt not in {"T20", "T20I", "IT20"}:
        return False
    if str(record.get("gender") or "").casefold() != target_gender:
        return False
    source = str(record.get("source_url") or record.get("source") or "").casefold()
    if "fenstats.in" in source and record.get("gender_evidence") != target_gender:
        return False
    if not str(record.get("date") or "") or str(record.get("date")) >= target_date:
        return False
    if any(tag in str(record.get("result") or "").casefold()
           for tag in ("dls", "revised target", "no result", "abandoned", "match abandoned")):
        return False
    wanted_ground = normalize_venue_name(venue)
    actual_ground = normalize_venue_name(record.get("venue"))
    return bool(wanted_ground and actual_ground == wanted_ground and valid_source(record.get("source_url") or record.get("source")))


def is_eligible_mens_t20_venue_row(record, venue, target_date):
    """Backward-compatible men's filter for existing callers/tests."""
    return is_eligible_t20_venue_row(record, venue, target_date, "male")


def primary_venue_sample_complete(rows, venue, target_date, target_gender="male"):
    """Return true only for ten unique, explicitly verified fixture-gender scorecards."""
    accepted = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("validation_status") != "verified":
            continue
        if not row.get("match_id") or not row.get("scorecard_verified", True):
            continue
        if is_eligible_t20_venue_row(row, venue, target_date, target_gender):
            accepted.append(row)
    keys = set()
    for row in accepted:
        date = str(row.get("date") or "")
        teams = frozenset(
            normalize_team_name(part)
            for part in re.split(r"\s+vs\s+", str(row.get("teams") or ""), flags=re.I)
        )
        scores = tuple(sorted(
            re.findall(r"^\s*(\d+)", part)[0]
            for part in re.split(r"\s+vs\s+", str(row.get("score") or ""), flags=re.I)
            if re.match(r"^\s*\d+", part)
        ))
        if date and len(teams) == 2 and len(scores) == 2:
            keys.add((date, teams, scores))
    return len(keys) >= 10

def build_same_ground_by_team(rows, team_names):
    """Return each finalist's five latest fixture-gender T20-family appearances at this venue."""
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
    target_gender = fixture_gender(match)
    gender_label = "Women's" if target_gender == "female" else "Men's"
    slug = venue_slug(venue)
    if not venue or not target_date or not slug:
        raise SystemExit("Google-discovered aggregate venue source: target venue/date missing.")

    # This step runs after every primary/alternative collector. Search with
    # Google only if those collectors still leave a verified exact-ground gap.
    if primary_venue_sample_complete(data.get("venue_last_10_matches") or [], venue, target_date, target_gender):
        data["google_discovered_venue_status"] = "skipped_primary_sources_complete"
        data["google_discovered_venue_source_urls"] = []
        data["google_discovered_venue_checked_at"] = datetime.now(timezone.utc).isoformat()
        DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Primary sources already supplied ten verified exact-ground scorecards; Google gap-fill skipped.")
        return

    fresh = []
    failures = []
    google_discovery_attempts = []
    google_discovered_urls = []
    discovery_block_status = ""
    # Search the matching gender's T20-family sources only.
    # ODI and Test records are never fallback samples for a T20 fixture.
    formats = [
        ("T20I", gender_label + " Twenty20 Internationals"),
        ("T20", gender_label + " Twenty20"),
    ]
    for match_format, label in formats:
        try:
            known_pages = KNOWN_VENUE_RECORD_PAGES.get(slug, {}).get(match_format) if target_gender == "male" else None
            if known_pages:
                results_url, totals_url = known_pages
            else:
                results_query = f'site:primecaptain.com/cricket/records/venues-grounds/ "{slug}" "{label}" Match results'
                totals_query = f'site:primecaptain.com/cricket/records/venues-grounds/ "{slug}" "{label}" Team Highest Innings Totals'
                results_url = discover_source_url(
                    results_query, slug, {"primecaptain.com", "www.primecaptain.com"},
                    alias_query=f"site:primecaptain.com/cricket/records/venues-grounds/ {venue.split(',')[0]} T20 match results",
                    attempts=google_discovery_attempts,
                )
                google_discovered_urls.append(results_url)
                totals_url = discover_source_url(
                    totals_query, slug, {"primecaptain.com", "www.primecaptain.com"},
                    alias_query=f"site:primecaptain.com/cricket/records/venues-grounds/ {venue.split(',')[0]} T20 innings totals",
                    attempts=google_discovery_attempts,
                )
                google_discovered_urls.append(totals_url)
            rows = collect_rows(results_url, totals_url, venue, target_date, match_format, target_gender)
            if results_url in google_discovered_urls and totals_url in google_discovered_urls:
                for row in rows:
                    row["google_discovered"] = True
            fresh.extend(rows)
            print(f"PrimeCaptain {match_format}: collected {len(rows)} exact-ground aggregate venue summaries (not batter/bowler-reconciled scorecards).")
        except DiscoveryError as exc:
            discovery_block_status = exc.status
            failures.append(f"{match_format}: {exc}")
            print(f"Google venue discovery {exc.status}: {exc}", file=sys.stderr)
        except Exception as exc:
            failures.append(f"{match_format}: {exc}")
            print(f"PrimeCaptain {match_format} venue source unavailable: {exc}", file=sys.stderr)

    merged = list(data.get("venue_last_10_matches") or []) + fresh
    unique = {}
    for item in merged:
        if not is_eligible_t20_venue_row(item, venue, target_date, target_gender):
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
                              if is_eligible_t20_venue_row(row, venue, target_date, target_gender))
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
        "source": "Verified fixture-gender T20-family exact-ground scorecards; five latest venue appearances per finalist.",
    })
    data["same_ground_last_5"] = same
    data["google_discovered_venue_checked_at"] = datetime.now(timezone.utc).isoformat()
    validated_google_rows = [
        row for row in fresh if row.get("google_discovered") is True
        and row.get("source") in google_discovered_urls
        and row.get("source_url") in google_discovered_urls
        and is_eligible_t20_venue_row(row, venue, target_date, target_gender)
    ]
    canonical_google_urls = sorted(set(google_discovered_urls))
    discovery_status = resolve_discovery_status(
        canonical_google_urls, validated_google_rows, discovery_block_status
    )
    data["google_discovered_venue_status"] = discovery_status
    data["google_discovered_venue_source_urls"] = canonical_google_urls
    data["google_discovered_venue_discovery_attempts"] = google_discovery_attempts
    data["google_discovered_venue_funnel"] = {
        "raw_result_count": sum(x["raw_result_count"] for x in google_discovery_attempts),
        "after_domain_filter_count": sum(x["after_domain_filter_count"] for x in google_discovery_attempts),
        "after_page_type_filter_count": sum(x["after_page_type_filter_count"] for x in google_discovery_attempts),
        "canonical_url_count": len(canonical_google_urls),
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Eligible {target_gender} T20-family exact-ground venue summaries: {len(ordered)}/10 (aggregate source tier).")
    if failures:
        print("Venue source warnings: " + "; ".join(failures), file=sys.stderr)
    if discovery_status != "success":
        print("Google gap-fill did not produce validated venue rows (" + discovery_status
              + "); independent source collection remains authoritative.", file=sys.stderr)
    if len(ordered) < 10:
        print("Venue sample remains " + str(len(ordered)) + "/10 after Google gap-fill; "
              "the final strict readiness validator will block an incomplete report.", file=sys.stderr)


def valid_source(value):
    parsed = urlparse(str(value or ""))
    return parsed.scheme == "https" and bool(parsed.netloc)


if __name__ == "__main__":
    main()
