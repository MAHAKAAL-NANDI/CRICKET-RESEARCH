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

from scripts.fetch_espn_player_histories import (
    DATA, FORMAT_ALIASES, fetch, norm, rows_from_html, to_record,
)

GOOGLE_LABEL = "Google-discovered ESPNcricinfo player profile and scorecards"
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
        if parsed.scheme == "https" and host in {"espncricinfo.com", "www.espncricinfo.com"} and match:
            self.current = {"url": urllib.parse.urlunsplit(("https", "www.espncricinfo.com", parsed.path.rstrip("/"), "", "")),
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
    name = str(player_name).strip()
    # Repeat Google discovery with distinct query formulations. Keep searching
    # after the first hit so ambiguous profiles are detected rather than silently
    # accepting whichever result happened to rank first.
    queries = (
        f'site:espncricinfo.com/cricketers/ "{name}" matches',
        f'site:espncricinfo.com/cricketers "{name}" T20 statistics',
        f'"{name}" ESPNcricinfo cricketer profile T20',
    )
    unique, failures = {}, []
    search = searcher or fetch
    for query in queries:
        url = GOOGLE_URL + urllib.parse.urlencode({"q": query, "num": "20"})
        try:
            page = search(url)
        except Exception as exc:
            code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
            if code == 429 or "429" in str(exc):
                raise RuntimeError("search_blocked_429: Google rate limited player-profile discovery.") from exc
            if "consent" in str(exc).casefold():
                raise RuntimeError("search_challenge_consent: Google redirected to a consent/challenge page.") from exc
            failures.append(f"{query}: {exc}")
            continue
        body = str(page or "")
        lowered = body.casefold()
        # Explicitly distinguish transport blocks from genuine empty search results.
        status_code = getattr(page, "status_code", None)
        if status_code == 429:
            raise RuntimeError("search_blocked_429: Google rate limited this query.")
        if not body.strip():
            raise RuntimeError("search_empty_body: Google returned an empty HTML body.")
        challenge_terms = (
            "unusual traffic", "recaptcha", "captcha", "consent.google.com",
            "before you continue to google", "our systems have detected",
            "automated queries", "sorry/index", "enable javascript to continue",
            "consent required", "traffic from your computer network",
        )
        if any(term in lowered for term in challenge_terms):
            status = "search_challenge_consent" if "consent" in lowered or "before you continue" in lowered else "search_challenge"
            raise RuntimeError(status + ": Google returned CAPTCHA, consent, or unusual-traffic markup.")
        if "www.google.com/sorry" in lowered or "google.com/sorry" in lowered:
            raise RuntimeError("search_challenge: Google unusual-traffic interstitial detected.")
        parser = GooglePlayerProfileParser()
        parser.feed(str(page or ""))
        for item in parser.profiles:
            unique[item["player_id"]] = item
    if not unique and failures:
        raise RuntimeError("All Google player-profile query variants failed: " + " | ".join(failures))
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


def collect_player_history(player, target_date, *, target_gender="male", searcher=None, fetcher=None):
    name = str(player.get("name") or "").strip()
    if not name:
        return 0
    profile = resolve_google_profile(name, searcher=searcher, fetcher=fetcher)
    fetcher = fetcher or fetch
    matches_url = profile["url"].rstrip("/") + "/matches"
    rows = rows_from_html(fetcher(matches_url))
    fresh = []
    for row in rows:
        record = to_record(row, target_date, name, profile["player_id"], target_gender)
        if record and record.get("format") in {"T20", "T20I"}:
            fresh.append(record)

    fetched_at = datetime.now(timezone.utc).isoformat()
    merged = {}
    for record in list(player.get("recent_matches") or []) + fresh:
        match_id = str(record.get("match_id") or "").strip()
        source_url = str(record.get("source_url") or record.get("source") or "").strip()
        source_name = str(record.get("source_name") or "").strip()
        match_date = str(record.get("match_date") or record.get("date") or "").strip()
        # Rows lacking the complete provenance tuple are not promotable evidence.
        if not match_id or not source_url.startswith("https://") or not source_name or not match_date:
            continue
        normalized = dict(record)
        normalized["source_url"] = source_url
        normalized["source_name"] = source_name
        normalized["match_date"] = match_date
        normalized.setdefault("fetched_at", fetched_at)
        prior = merged.get(match_id)
        if prior is None:
            merged[match_id] = normalized
        else:
            # Preserve the stronger existing row; fill only absent details.
            for key, value in normalized.items():
                if prior.get(key) in (None, "") and value not in (None, ""):
                    prior[key] = value
    ordered = sorted(merged.values(), key=lambda item: str(item.get("match_date") or item.get("date") or ""), reverse=True)[:10]
    if not ordered:
        raise RuntimeError("search_zero_verified_records: Google profile yielded no eligible, fully sourced T20/T20I scorecards.")

    existing_status = str(player.get("history_status") or "")
    existing_rows = list(player.get("recent_matches") or [])
    existing_complete10 = existing_status == "verified_10_recent" or (existing_status == "complete_last_10" and len(existing_rows) >= 10)
    existing_short = existing_status == "verified_short_career" or existing_status == "complete_career_under_10"
    if existing_complete10 and len(ordered) < 10:
        # Monotonic protection: a weaker refresh cannot downgrade verified coverage.
        player["history_status"] = existing_status
        player["history_checked_at"] = fetched_at
        return len(fresh)
    player["recent_matches"] = ordered
    player["history_required_records"] = 10
    player["history_verified_records"] = len(ordered)
    if len(ordered) == 10:
        player["history_status"] = "verified_10_recent"
    elif existing_short:
        player["history_status"] = existing_status
    else:
        player["history_status"] = "partial_verified_history"
    player["history_checked_at"] = fetched_at
    checked = list(player.get("history_sources_checked") or [])
    if GOOGLE_LABEL not in checked:
        checked.append(GOOGLE_LABEL)
    player["history_sources_checked"] = checked
    player["history_coverage_note"] = f"{len(ordered)}/10 sourced T20-family scorecards after Google profile discovery."
    return len(fresh)


def main(searcher=None, fetcher=None):
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("Google player-history discovery skipped: invalid target date.", file=sys.stderr)
        return 0

    target_gender = str(target.get("gender") or "").casefold()
    if target_gender not in {"male", "female"}:
        labels = " ".join(str(target.get(k) or "") for k in ("team_1", "team_2", "competition")).casefold()
        target_gender = "female" if "women" in labels or "female" in labels else "male"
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
                count = collect_player_history(player, target_date, target_gender=target_gender, searcher=searcher, fetcher=fetcher)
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
