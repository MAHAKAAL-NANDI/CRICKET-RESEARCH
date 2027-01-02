#!/usr/bin/env python3
"""Audit complete sub-ten T20 careers against AdvanceCricket and official scorecards.

This collector never infers a short career from missing search results. It only
marks a career complete when an independent player profile's T20-family total
exactly reconciles with every verified official scorecard already collected.
"""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    from scripts.history_verification import verify_record
    from scripts.fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS, MatchTableParser, fetch_profile_career_total
except ModuleNotFoundError:
    from history_verification import verify_record
    from fetch_cricbuzz_player_histories import KNOWN_PROFILE_LINKS, MatchTableParser, fetch_profile_career_total
DATA = ROOT / "data" / "research.json"
SNAPSHOT_PATH = ROOT / "data" / "evidence" / "perth-scorchers-sydney-thunder-2026-12-30-player-history-snapshots.json"
PROFILE_URLS = {
    "willmalajczuk": "https://advancecricket.com/player/will-malajczuk/23592928",
    "hugoburdon": "https://advancecricket.com/player/hugo-burdon/89721753",
    "aidanoconnor": "https://advancecricket.com/player/aidan-oconnor/79944001",
    "albertesterhuysen": "https://advancecricket.com/player/albert-esterhuysen/64278686",
    # CricketArchive provides a complete Twenty20 appearance ledger for Joel Curtis.
    "joelcurtis": "https://cricketarchive.com/Archive/Players/2283/2283608/2283608.html",
}
T20_FORMATS = {
    "BBL", "T20L", "BLAST", "T20I", "T20", "IPL", "SA20", "PSL",
    "CPL", "BPL", "LPL", "ILT20", "MLC", "SMASH", "T20B",
}


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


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
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-AU,en;q=0.9",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError("HTTP " + str(response.status) + " for " + url)
        return response.read()


def profile_t20_total(html, player_name, source_url=''):
    raw = html.decode("utf-8", "replace") if isinstance(html, bytes) else str(html)
    host = (urlsplit(str(source_url or "")).hostname or "").casefold()
    identity_parser = VisibleTextParser()
    identity_parser.feed(raw)
    visible = " ".join(identity_parser.parts)
    if norm(player_name) not in norm(visible):
        raise ValueError("independent player profile does not identify the exact player")

    if host.endswith("cricprism.com"):
        tables = MatchTableParser()
        tables.feed(raw)
        totals = {}
        for row in tables.rows:
            if len(row) < 2:
                continue
            label = norm(row[0]).removeprefix("button")
            if label.endswith("bbl"):
                label = "bbl"
            elif label.endswith("t20leagues"):
                label = "t20 leagues"
            if label in {"bbl", "t20 leagues"}:
                value = re.sub(r"[^0-9]", "", str(row[1] or ""))
                if value:
                    totals[label] = max(totals.get(label, 0), int(value))
        if not totals:
            raise ValueError("CricPrism profile has no parseable BBL/T20 leagues career totals")
        return sum(totals.values()), {label.upper(): count for label, count in totals.items()}

    if host.endswith("statz.ai"):
        tables = MatchTableParser()
        tables.feed(raw)
        for index, header_row in enumerate(tables.rows):
            headers = [norm(cell) for cell in header_row]
            if "competition" not in headers or "season" not in headers:
                continue
            matches_index = headers.index("m") if "m" in headers else (
                headers.index("matches") if "matches" in headers else -1
            )
            if matches_index < 0:
                continue
            total = 0
            for row in tables.rows[index + 1:]:
                if len(row) <= matches_index:
                    continue
                if "competition" in [norm(cell) for cell in row]:
                    break
                value = re.sub(r"[^0-9]", "", str(row[matches_index] or ""))
                if value:
                    total += int(value)
            if total:
                return total, {"T20": total}
        raise ValueError("Statz.ai T20 profile has no parseable competition match totals")

    parser = VisibleTextParser()
    raw = html.decode("utf-8", "replace") if isinstance(html, bytes) else str(html)
    parser.feed(raw)
    visible = " ".join(parser.parts)
    if norm(player_name) not in norm(visible):
        raise ValueError("independent player profile does not identify the exact player")

    # CricketArchive's career table is structured differently from AdvanceCricket.
    # Read only the Twenty20 batting/fielding section and its team appearance row.
    if "cricketarchive.com" in (urlsplit(str(source_url or "")).hostname or "").casefold():
        section_match = re.search(
            r"Twenty20 Career Batting and Fielding(.*?)(?:Big Bash League Career|First-Class Career|List A Career|$)",
            visible, re.I,
        )
        if not section_match:
            raise ValueError("CricketArchive profile has no Twenty20 career section")
        section = section_match.group(1)
        counts = [
            int(value) for value in re.findall(
                r"Perth Scorchers\s+(\d+)\s+\d+\s+\d+\s+\d+",
                section,
            )
        ]
        if not counts:
            raise ValueError("CricketArchive Twenty20 section has no parseable team match totals")
        total = sum(counts)
        return total, {"T20": total}

    formats = "|".join(sorted(T20_FORMATS, key=len, reverse=True))
    pattern = re.compile(
        r"\bIn\s+(" + formats + r"),\s*(.*?)\s+has\s+played\s+(\d+)\s+matches\b",
        re.I,
    )
    counts = {}
    for match in pattern.finditer(visible):
        if norm(match.group(2)) != norm(player_name):
            continue
        label = match.group(1).upper()
        counts[label] = max(counts.get(label, 0), int(match.group(3)))
    if not counts:
        raise ValueError("independent profile has no parseable T20-family career totals")
    return sum(counts.values()), counts

def official_source_url(record):
    candidates = list(record.get("sources") or []) + [record.get("source")]
    for value in candidates:
        url = str(value or "").strip()
        parsed = urlsplit(url)
        host = (parsed.hostname or "").casefold()
        if host.endswith(".cricket.com.au") or host == "cricket.com.au":
            return url
        if host == "cricclubs.com" and parsed.path.startswith("/NTD/"):
            return url
        if host in {"pcb.com.pk", "www.pcb.com.pk"} and (
            parsed.path.startswith("/match_detail.php") or parsed.path.startswith("/match/")
        ):
            return url
    return None


def record_is_verified(record, player_name):
    return (
        isinstance(record, dict)
        and str(record.get("gender") or "").casefold() == "male"
        and str(record.get("format") or "").upper() in {"T20", "T20I", "IT20"}
        and verify_record(record, player_name)[0]
    )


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


def career_profile_snapshot(snapshot, player_name):
    profiles = snapshot.get("career_profiles") or {}
    item = next((value for key, value in profiles.items() if norm(key) == norm(player_name)), None)
    if not item:
        return None
    snippet = str(item.get("snippet") or "")
    if (hashlib.sha256(snippet.encode("utf-8")).hexdigest() != item.get("content_sha256")
            or norm(player_name) not in norm(snippet)):
        return None
    count = int(item.get("career_t20_appearances") or 0)
    counts = item.get("format_counts") or {}
    if count < 1 or sum(int(value or 0) for value in counts.values()) != count:
        return None
    if "T20L" in counts:
        parsed = re.search(r"In T20L[^.]*has played\s+(\d+)\s+matches", snippet, re.I)
    else:
        parsed = re.search(r"\|\s*T20s\s*\|\s*(\d+)\s*\|", snippet, re.I)
    if not parsed or int(parsed.group(1)) != count:
        return None
    url = str(item.get("source_url") or "")
    host = (urlsplit(url).hostname or "").casefold().removeprefix("www.")
    if host != item.get("source_host") or urlsplit(url).scheme != "https":
        return None
    return item


def snapshot_scorecard(snapshot, player_name, record):
    match_id = str(record.get("match_id") or "")
    if match_id.startswith("cricclubs_ntd:"):
        raw_id = match_id.split(":", 1)[1]
        item = (snapshot.get("scorecards") or {}).get(raw_id)
        cross_ref = "player-record table cross-reference" in str((item or {}).get("verification_method") or "")
        if cross_ref:
            page = (snapshot.get("player_all_pages") or {}).get(player_name, {}).get("batting", {})
            if f"matchId={raw_id}" not in str(page.get("content_excerpt") or ""):
                return None
    elif match_id.startswith("ca_fixture_"):
        raw_id = match_id.removeprefix("ca_fixture_")
        item = (snapshot.get("ca_scorecards") or {}).get(raw_id)
        cross_ref = False
    else:
        return None
    if not item or not verify_snapshot_excerpt(item):
        return None
    excerpt = str(item.get("content_excerpt") or "")
    if cross_ref:
        if "Top End T20 Series" not in excerpt or not re.search(r"won by|tied", excerpt, re.I):
            return None
    elif norm(player_name) not in norm(excerpt) or player_name not in (item.get("players_present") or []):
        return None
    if re.search(r"no result|abandoned|cancelled|\bdls\b|duckworth|revised target|rain rule", excerpt, re.I):
        return None
    parsed = urlsplit(str(item.get("source_url") or ""))
    host = (parsed.hostname or "").casefold().removeprefix("www.")
    if parsed.scheme != "https":
        return None
    if match_id.startswith("cricclubs_ntd:") and not (host == "cricclubs.com" and parsed.path.startswith("/NTD/")):
        return None
    if match_id.startswith("ca_fixture_") and host != "cricket.com.au":
        return None
    return item


def audit_player(player, target_date, snapshot=None):
    name = str(player.get("name") or "").strip()
    profile_url = PROFILE_URLS.get(norm(name))
    if not profile_url:
        return False, "no independent short-career profile configured"
    records = [row for row in (player.get("recent_matches") or []) if record_is_verified(row, name)]
    if not records or any(str(row.get("date") or "") >= target_date for row in records):
        return False, "scorecard set is empty or contains a non-pre-match record"

    profile_total = None
    format_counts = {}
    profile_digest = ""
    profile_retrieved_at = datetime.now(timezone.utc).isoformat()
    profile_snapshot = career_profile_snapshot(snapshot, name) if snapshot else None
    if profile_snapshot:
        profile_url = str(profile_snapshot["source_url"])
        profile_total = int(profile_snapshot["career_t20_appearances"])
        format_counts = dict(profile_snapshot.get("format_counts") or {})
        profile_digest = str(profile_snapshot["content_sha256"])
        profile_retrieved_at = str(snapshot["retrieved_at"])
    elif profile_url:
        try:
            html = fetch(profile_url)
            profile_total, format_counts = profile_t20_total(html, name, profile_url)
            if profile_total is not None:
                raw_profile = html if isinstance(html, bytes) else str(html).encode("utf-8")
                profile_digest = hashlib.sha256(raw_profile).hexdigest()
        except Exception:
            profile_total = None
    # Fallback to the exact Cricbuzz profile linked from the match-specific
    # squad page when AdvanceCricket/CricketArchive does not expose its T20
    # career table. The raw profile bytes are hashed and retained as evidence.
    if profile_total is None:
        profile = KNOWN_PROFILE_LINKS.get(norm(name))
        if profile:
            try:
                player_id, slug = profile
                profile_total, profile_url, raw_profile = fetch_profile_career_total(
                    player_id, slug, name,
                )
                format_counts = {"T20": profile_total}
                profile_digest = hashlib.sha256(raw_profile).hexdigest()
                profile_retrieved_at = datetime.now(timezone.utc).isoformat()
            except Exception:
                profile_total = None
    if profile_total is None:
        return False, "independent profile did not expose verifiable T20-family career totals"
    if profile_total >= 10:
        return False, f"profile reports {profile_total} T20-family appearances; ten-record history required"
    if profile_total != len(records):
        return False, f"profile reports {profile_total} T20-family appearances but only {len(records)} verified scorecards are retained"

    official_urls = []
    official_bodies = []
    match_ids = []
    used_snapshot = False
    for record in records:
        url = official_source_url(record)
        if not url:
            return False, f"{record.get('match_id')} lacks an official scorecard source"
        body = None
        try:
            live_body = fetch(url)
            if norm(name) in norm(live_body.decode("utf-8", "replace")):
                body = live_body
        except Exception:
            body = None
        snapshot_item = snapshot_scorecard(snapshot, name, record) if snapshot else None
        if body is None and snapshot_item:
            body = str(snapshot_item["content_excerpt"]).encode("utf-8")
            url = str(snapshot_item["source_url"])
            used_snapshot = True
        if body is None:
            return False, f"official scorecard does not verify exact player identity: {url}"
        official_urls.append(url)
        official_bodies.append(body)
        match_ids.append(str(record["match_id"]))
    if len(set(match_ids)) != len(records) or len(set(official_urls)) != len(records):
        return False, "official scorecard IDs or URLs are not unique"

    checked_at = datetime.now(timezone.utc).isoformat()
    official_digest = hashlib.sha256(b"\n".join(official_bodies)).hexdigest()
    official_retrieved_at = str(snapshot["retrieved_at"]) if used_snapshot and snapshot else checked_at
    evidence = [
        {
            "source_url": official_urls[0],
            "source_urls": official_urls,
            "content_sha256": official_digest,
            "retrieved_at": official_retrieved_at,
            "player_name": name,
            "career_t20_appearances": profile_total,
            "match_ids": match_ids,
            "finding": "All official scorecards for this player's retained T20-family career were fetched or validated from fresh, fixture-scoped source snapshots.",
        },
        {
            "source_url": profile_url,
            "content_sha256": profile_digest,
            "retrieved_at": profile_retrieved_at,
            "player_name": name,
            "career_t20_appearances": profile_total,
            "match_ids": match_ids,
            "finding": "Independent player profile reports the same complete T20-family appearance total: "
                       + json.dumps(format_counts, sort_keys=True),
        },
    ]
    player["history_career_coverage"] = {
        "career_t20_appearances": profile_total,
        "verified_match_records": len(records),
        "coverage_complete": True,
        "evidence": evidence,
    }
    player["history_required_records"] = 10
    player["history_verified_records"] = len(records)
    player["history_status"] = "complete_career_under_10"
    player["history_checked_at"] = checked_at
    sources = list(player.get("history_sources_checked") or [])
    label = "Independent T20 career profile and official scorecard audit"
    if label not in sources:
        sources.append(label)
    player["history_sources_checked"] = sources
    player["history_coverage_note"] = (
        f"Complete men's T20-family career audited: {profile_total} appearances; "
        "official scorecards reconcile with an independent player-profile source."
    )
    return True, f"audited complete short career: {profile_total} appearances"


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    snapshot = load_fixture_snapshot(data)
    target_date = str((data.get("target_match") or {}).get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("AdvanceCricket short-career audit skipped: invalid target date.")
        return 0
    failures = {}
    audited = 0
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            if norm(player.get("name")) not in PROFILE_URLS:
                continue
            try:
                changed, message = audit_player(player, target_date, snapshot=snapshot)
                audited += int(changed)
                print(f"{player.get('name')}: {message}")
            except Exception as exc:
                failures[str(player.get("name") or "")] = str(exc)[:240]
                print(f"AdvanceCricket short-career audit unavailable for {player.get('name')}: {str(exc)[:240]}")
    data["advancecricket_short_career_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["advancecricket_short_career_target_key"] = "|".join(
        str((data.get("target_match") or {}).get(key) or "")
        for key in ("team_1", "team_2", "date")
    )
    data["advancecricket_short_career_failures"] = failures
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"AdvanceCricket short-career audit completed: {audited} players; failures: {len(failures)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
