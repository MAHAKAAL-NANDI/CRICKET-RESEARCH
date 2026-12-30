#!/usr/bin/env python3
"""Use Google to discover player-scoped ESPNcricinfo profile pages and scorecards.

Google results are discovery hints only. A candidate profile is fetched and its
visible identity checked before its match-history page is parsed. Match rows
require genuine ESPN scorecard IDs; no search snippets or synthetic IDs become
player-history evidence.
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

# Direct script execution places scripts/ on sys.path; add the repository root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.serper_search import search_google_html

from scripts.fetch_espn_player_histories import (
    DATA, FORMAT_ALIASES, fetch, norm, rows_from_html, to_record,
)

GOOGLE_LABEL = "Google-discovered Cricinfo/ESPNcricinfo player profile and scorecards"
GOOGLE_URL = "https://www.google.com/search?"
PROFILE_RE = re.compile(r"^/cricketers/([a-z0-9-]+)-(\d+)/?$", re.I)


class GooglePlayerProfileParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current = None
        self.profiles = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        parsed = urllib.parse.urlsplit(href)
        if parsed.path.startswith("/url"):
            params = urllib.parse.parse_qs(parsed.query)
            href = (params.get("q") or params.get("url") or [""])[0]
            parsed = urllib.parse.urlsplit(href)
        host = (parsed.hostname or "").casefold()
        match = PROFILE_RE.match(parsed.path)
        if parsed.scheme == "https" and host in {
                "cricinfo.com", "www.cricinfo.com",
                "espncricinfo.com", "www.espncricinfo.com",
        } and match:
            # Cricinfo now serves the same player-history pages on cricinfo.com;
            # normalize legacy ESPNcricinfo result links to the reachable host.
            self.current = {"url": urllib.parse.urlunsplit(("https", "www.cricinfo.com", parsed.path.rstrip("/"), "", "")),
                            "slug": match.group(1), "player_id": match.group(2), "text": []}

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.current["label"] = " ".join(" ".join(self.current.pop("text")).split())
            self.profiles.append(self.current)
            self.current = None


class ProfileIdentityParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.identity_text = []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "meta" and attrs.get("property") in {"og:title", "twitter:title"}:
            self.identity_text.append(attrs.get("content") or "")
        if tag == "h1":
            self.in_title = True

    def handle_data(self, data):
        if self.in_title and data.strip():
            self.identity_text.append(data.strip())

    def handle_endtag(self, tag):
        if tag in {"title", "h1"}:
            self.in_title = False


def google_profile_candidates(player_name, searcher=None):
    query = '(site:cricinfo.com/cricketers/ OR site:espncricinfo.com/cricketers/) "' + str(player_name).strip() + '" matches'
    url = GOOGLE_URL + urllib.parse.urlencode({"q": query, "num": "20"})
    html = search_google_html(query, num=20) if searcher is None else searcher(url)
    lowered = str(html or "").casefold()
    if any(term in lowered for term in ("unusual traffic", "recaptcha", "captcha", "consent.google.com")):
        raise RuntimeError("Google player-profile discovery returned a challenge page.")
    parser = GooglePlayerProfileParser()
    parser.feed(str(html or ""))
    unique = {}
    for item in parser.profiles:
        unique[item["player_id"]] = item
    return list(unique.values())


def resolve_google_profile(player_name, *, searcher=None, fetcher=None):
    fetcher = fetcher or fetch
    candidates = google_profile_candidates(player_name, searcher=searcher)
    matches = []
    wanted = norm(player_name)
    for candidate in candidates:
        try:
            html = fetcher(candidate["url"])
        except Exception:
            continue
        identity = ProfileIdentityParser()
        identity.feed(str(html or ""))
        visible = norm(" ".join(identity.identity_text))
        if wanted and wanted in visible:
            matches.append(candidate)
    ids = {item["player_id"] for item in matches}
    if len(ids) != 1:
        raise RuntimeError("Google did not resolve one uniquely identity-verified ESPNcricinfo profile for " + str(player_name))
    return matches[0]


def collect_player_history(player, target_date, *, searcher=None, fetcher=None):
    name = str(player.get("name") or "").strip()
    if not name:
        return 0
    profile = resolve_google_profile(name, searcher=searcher, fetcher=fetcher)
    fetcher = fetcher or fetch
    matches_url = profile["url"].rstrip("/") + "/matches"
    rows = rows_from_html(fetcher(matches_url))
    fresh = []
    for row in rows:
        record = to_record(row, target_date, name, profile["player_id"], profile_url=profile["url"])
        if record and record.get("format") in {"T20", "T20I"}:
            fresh.append(record)

    merged = {}
    for record in list(player.get("recent_matches") or []) + fresh:
        match_id = str(record.get("match_id") or "").strip()
        source = str(record.get("source") or "").strip()
        if not match_id or not source.startswith("https://"):
            continue
        merged.setdefault(match_id, record)
    ordered = sorted(merged.values(), key=lambda item: str(item.get("date") or ""), reverse=True)[:10]
    if not ordered:
        raise RuntimeError("Google-discovered profile yielded no eligible sourced men's T20/T20I scorecards.")

    player["recent_matches"] = ordered
    player["history_required_records"] = 10
    player["history_verified_records"] = len(ordered)
    if len(ordered) == 10:
        player["history_status"] = "complete_last_10"
    elif player.get("history_status") != "complete_career_under_10":
        player["history_status"] = "partial_verified_history"
    player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    checked = list(player.get("history_sources_checked") or [])
    if GOOGLE_LABEL not in checked:
        checked.append(GOOGLE_LABEL)
    player["history_sources_checked"] = checked
    player["history_coverage_note"] = f"{len(ordered)}/10 sourced men's T20-family scorecards after Google profile discovery."
    return len(fresh)


def main(searcher=None, fetcher=None):
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("Google player-history discovery skipped: invalid target date.", file=sys.stderr)
        return 0

    updated, failures = 0, {}
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            records = player.get("recent_matches") or []
            coverage = player.get("history_career_coverage") or {}
            if (player.get("history_status") == "complete_career_under_10"
                    and coverage.get("coverage_complete") is True):
                continue
            if len({str(row.get("match_id") or "") for row in records if row.get("match_id")}) >= 10:
                continue
            name = str(player.get("name") or "Unknown")
            try:
                count = collect_player_history(player, target_date, searcher=searcher, fetcher=fetcher)
                updated += bool(count)
                print(f"Google player history: {name} added {count} scorecards.")
            except Exception as exc:
                failures[name] = str(exc)
                print(f"Google player history unavailable for {name}: {exc}", file=sys.stderr)

    data["google_player_history_checked_at"] = datetime.now(timezone.utc).isoformat()
    data["google_player_history_updated_count"] = updated
    data["google_player_history_failures"] = failures
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Google player-history discovery updated {updated} players; failures: {len(failures)}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("Google player-history discovery failed safely: " + str(exc), file=sys.stderr)
        raise SystemExit(0)
