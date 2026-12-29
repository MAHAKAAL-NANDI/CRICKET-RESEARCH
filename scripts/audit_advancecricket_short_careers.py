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
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
PROFILE_URLS = {
    "willmalajczuk": "https://advancecricket.com/player/will-malajczuk/23592928",
    "hugoburdon": "https://advancecricket.com/player/hugo-burdon/89721753",
    "aidanoconnor": "https://advancecricket.com/player/aidan-oconnor/79944001",
    "albertesterhuysen": "https://advancecricket.com/player/albert-esterhuysen/64278686",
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


def profile_t20_total(html, player_name):
    parser = VisibleTextParser()
    parser.feed(html.decode("utf-8", "replace") if isinstance(html, bytes) else str(html))
    visible = " ".join(parser.parts)
    if norm(player_name) not in norm(visible):
        raise ValueError("AdvanceCricket profile does not identify the exact player")
    formats = "|".join(sorted(T20_FORMATS, key=len, reverse=True))
    pattern = re.compile(
        r"\bIn\s+(" + formats + r")\s*,\s*(.*?)\s+has\s+played\s+(\d+)\s+matches\b",
        re.I,
    )
    counts = {}
    for match in pattern.finditer(visible):
        if norm(match.group(2)) != norm(player_name):
            continue
        label = match.group(1).upper()
        counts[label] = max(counts.get(label, 0), int(match.group(3)))
    if not counts:
        raise ValueError("AdvanceCricket profile has no parseable T20-family career totals")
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
    return None


def record_is_verified(record):
    return (
        isinstance(record, dict)
        and bool(str(record.get("match_id") or "").strip())
        and bool(str(record.get("date") or "").strip())
        and bool(str(record.get("opponent") or "").strip())
        and str(record.get("gender") or "").casefold() == "male"
        and str(record.get("format") or "").upper() in {"T20", "T20I", "IT20"}
        and isinstance(record.get("batting"), dict) and bool(record.get("batting"))
        and isinstance(record.get("bowling"), dict) and bool(record.get("bowling"))
    )


def audit_player(player, target_date):
    name = str(player.get("name") or "").strip()
    profile_url = PROFILE_URLS.get(norm(name))
    if not profile_url:
        return False, "no independent short-career profile configured"
    html = fetch(profile_url)
    total, format_counts = profile_t20_total(html, name)
    records = [row for row in (player.get("recent_matches") or []) if record_is_verified(row)]
    if total >= 10:
        return False, f"profile reports {total} T20-family appearances; ten-record history required"
    if total != len(records):
        return False, f"profile reports {total} T20-family appearances but only {len(records)} verified scorecards are retained"
    if not records or any(str(row.get("date") or "") >= target_date for row in records):
        return False, "scorecard set is empty or contains a non-pre-match record"

    official_urls = []
    official_bodies = []
    match_ids = []
    for record in records:
        url = official_source_url(record)
        if not url:
            return False, f"{record.get('match_id')} lacks an official scorecard source"
        body = fetch(url)
        if norm(name) not in norm(body.decode("utf-8", "replace")):
            return False, f"official scorecard does not identify {name}: {url}"
        official_urls.append(url)
        official_bodies.append(body)
        match_ids.append(str(record["match_id"]))
    if len(set(match_ids)) != len(records) or len(set(official_urls)) != len(records):
        return False, "official scorecard IDs or URLs are not unique"

    checked_at = datetime.now(timezone.utc).isoformat()
    official_digest = hashlib.sha256(b"\n".join(official_bodies)).hexdigest()
    profile_digest = hashlib.sha256(html).hexdigest()
    evidence = [
        {
            "source_url": official_urls[0],
            "source_urls": official_urls,
            "content_sha256": official_digest,
            "retrieved_at": checked_at,
            "player_name": name,
            "career_t20_appearances": total,
            "match_ids": match_ids,
            "finding": "All official scorecards for this player's retained T20-family career were fetched and reconciled.",
        },
        {
            "source_url": profile_url,
            "content_sha256": profile_digest,
            "retrieved_at": checked_at,
            "player_name": name,
            "career_t20_appearances": total,
            "match_ids": match_ids,
            "finding": "AdvanceCricket's independent player profile reports the same complete T20-family appearance total: "
                       + json.dumps(format_counts, sort_keys=True),
        },
    ]
    player["history_career_coverage"] = {
        "career_t20_appearances": total,
        "verified_match_records": len(records),
        "coverage_complete": True,
        "evidence": evidence,
    }
    player["history_required_records"] = 10
    player["history_verified_records"] = len(records)
    player["history_status"] = "complete_career_under_10"
    player["history_checked_at"] = checked_at
    sources = list(player.get("history_sources_checked") or [])
    if "AdvanceCricket independent career audit" not in sources:
        sources.append("AdvanceCricket independent career audit")
    player["history_sources_checked"] = sources
    player["history_coverage_note"] = (
        f"Complete men's T20-family career audited: {total} appearances; "
        "official scorecards reconcile with the independent AdvanceCricket profile."
    )
    return True, f"audited complete short career: {total} appearances"


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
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
                changed, message = audit_player(player, target_date)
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
