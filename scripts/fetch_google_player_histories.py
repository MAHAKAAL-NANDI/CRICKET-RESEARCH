#!/usr/bin/env python3
"""Find ten verified T20 scorecards per published-squad player using up to 50 Google rounds.

Google is discovery only: profile identity is checked on ESPNcricinfo and each
history row must contain a real ESPN scorecard URL/ID and pass the shared parser.
Searches run independently for each player and stop as soon as ten unique records
are verified. Missing histories remain explicitly incomplete after round 50.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.fetch_espn_player_histories import DATA, fetch, norm, rows_from_html, to_record

GOOGLE_URL = "https://www.google.com/search?"
GOOGLE_LABEL = "Google 50-round player-specific ESPNcricinfo scorecard discovery"
PROFILE_RE = re.compile(r"^/cricketers/([a-z0-9-]+)-(\d+)/?$", re.I)
MAX_ROUNDS = 50

def google_search(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CricketResearch/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(request, timeout=12) as response:
        if response.status != 200:
            raise RuntimeError(f"Google search returned HTTP {response.status}")
        return response.read().decode("utf-8", errors="replace")


class ProfileLinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.profiles = []
        self.current = None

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
            self.current = {
                "url": urllib.parse.urlunsplit(("https", "www.espncricinfo.com", parsed.path.rstrip("/"), "", "")),
                "slug": match.group(1), "player_id": match.group(2), "label": [],
            }

    def handle_data(self, data):
        if self.current is not None and data.strip():
            self.current["label"].append(data.strip())

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.current["label"] = " ".join(self.current["label"])
            self.profiles.append(self.current)
            self.current = None


class IdentityParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values = []
        self.capture = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"title", "h1"}:
            self.capture = True
        if tag == "meta" and attrs.get("property") in {"og:title", "twitter:title"}:
            self.values.append(attrs.get("content") or "")

    def handle_data(self, data):
        if self.capture and data.strip():
            self.values.append(data.strip())

    def handle_endtag(self, tag):
        if tag in {"title", "h1"}:
            self.capture = False


def _query_for_round(name, round_number, target_date):
    year = str(target_date)[:4]
    variants = (
        f'site:espncricinfo.com/cricketers "{name}" T20 matches',
        f'site:espncricinfo.com/cricketers "{name}" player profile',
        f'"{name}" ESPNcricinfo T20 scorecards',
        f'site:espncricinfo.com/series "{name}" "full-scorecard" T20',
        f'"{name}" T20I T20 domestic cricket ESPNcricinfo',
        f'site:espncricinfo.com "{name}" batting bowling T20',
        f'"{name}" cricketer profile match history',
        f'site:espncricinfo.com/cricketers "{name}" {year}',
        f'"{name}" "T20" "full scorecard" cricinfo',
        f'site:espncricinfo.com/series "{name}" T20 scorecard',
    )
    variant = variants[(round_number - 1) % len(variants)]
    page = (round_number - 1) // len(variants)
    return variant, page * 10


def _profile_candidates(html):
    parser = ProfileLinkParser()
    parser.feed(str(html or ""))
    unique = {}
    for item in parser.profiles:
        unique[item["player_id"]] = item
    return list(unique.values())


def _identity_matches(html, player_name):
    parser = IdentityParser()
    parser.feed(str(html or ""))
    visible = norm(" ".join(parser.values))
    return bool(norm(player_name) and norm(player_name) in visible)


def _eligible_record(row, target_date):
    if not isinstance(row, dict):
        return False
    try:
        day = datetime.strptime(str(row.get("date") or "")[:10], "%Y-%m-%d").date()
        cutoff = datetime.strptime(str(target_date)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return False
    if day >= cutoff or str(row.get("format") or "").upper() not in {"T20", "T20I", "IT20"}:
        return False
    if str(row.get("gender") or "").casefold() not in {"male", "men", "m"}:
        return False
    if not str(row.get("match_id") or "").strip() or not str(row.get("opponent") or "").strip():
        return False
    urls = []
    for value in (row.get("source"), row.get("source_url")):
        if isinstance(value, str) and value.startswith("https://"):
            urls.append(value)
    for value in row.get("sources") or []:
        if isinstance(value, dict):
            value = value.get("url") or value.get("source_url")
        if isinstance(value, str) and value.startswith("https://"):
            urls.append(value)
    return bool(urls) and isinstance(row.get("batting"), dict) and bool(row["batting"]) and isinstance(row.get("bowling"), dict) and bool(row["bowling"])


def _merge_records(existing, incoming, target_date):
    merged = {}
    for row in list(existing or []) + list(incoming or []):
        if not _eligible_record(row, target_date):
            continue
        # Match date + opponent + format across providers so provider-specific
        # scorecard IDs cannot make one appearance count twice.
        key = (str(row.get("date") or "")[:10], norm(row.get("opponent")),
               str(row.get("format") or "").upper())
        merged.setdefault(key, row)
    return sorted(merged.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:10]


def collect_player_history(player, target_date, *, searcher=None, fetcher=None, max_rounds=MAX_ROUNDS):
    """Run up to 50 Google rounds for this player, stopping at ten verified rows."""
    name = str(player.get("name") or "").strip()
    if not name:
        return {"rounds": 0, "verified_records": 0, "complete": False}
    searcher = searcher or google_search
    fetcher = fetcher or fetch
    records = _merge_records(player.get("recent_matches") or [], [], target_date)
    checked_profiles = set()
    verified_profiles = {}
    rounds_used = 0
    errors = []
    for round_number in range(1, min(int(max_rounds), MAX_ROUNDS) + 1):
        rounds_used = round_number
        query, start = _query_for_round(name, round_number, target_date)
        url = GOOGLE_URL + urllib.parse.urlencode({"q": query, "num": "20", "start": str(start)})
        try:
            page = searcher(url)
            lowered = str(page or "").casefold()
            if any(term in lowered for term in ("unusual traffic", "recaptcha", "captcha", "consent.google.com")):
                raise RuntimeError("Google returned a CAPTCHA/consent challenge")
            candidates = _profile_candidates(page)
        except Exception as exc:
            errors.append(f"round {round_number}: {str(exc)[:160]}")
            continue

        for candidate in candidates:
            profile_id = candidate["player_id"]
            if profile_id not in checked_profiles:
                checked_profiles.add(profile_id)
                try:
                    profile_html = fetcher(candidate["url"])
                    if _identity_matches(profile_html, name):
                        verified_profiles[profile_id] = candidate
                except Exception as exc:
                    errors.append(f"round {round_number}, profile {profile_id}: {str(exc)[:160]}")
        # Advance the ESPN history page for every identity-verified profile on
        # every round. This is what lets later rounds find older appearances.
        for profile_id, candidate in verified_profiles.items():
            try:
                matches_url = candidate["url"].rstrip("/") + "/matches?" + urllib.parse.urlencode({"page": str(round_number)})
                history_html = fetcher(matches_url)
                fresh = []
                for row in rows_from_html(history_html):
                    record = to_record(row, target_date, name, profile_id)
                    if record and record.get("format") in {"T20", "T20I", "IT20"}:
                        fresh.append(record)
                records = _merge_records(records, fresh, target_date)
            except Exception as exc:
                errors.append(f"round {round_number}, profile {profile_id}: {str(exc)[:160]}")
        if len(records) >= 10:
            break

    player["recent_matches"] = records
    player["history_required_records"] = 10
    player["history_verified_records"] = len(records)
    player["history_status"] = "complete_last_10" if len(records) >= 10 else (
        "partial_verified_history" if records else "no_verified_records_in_checked_sources"
    )
    player["history_checked_at"] = datetime.now(timezone.utc).isoformat()
    sources = list(player.get("history_sources_checked") or [])
    if GOOGLE_LABEL not in sources:
        sources.append(GOOGLE_LABEL)
    player["history_sources_checked"] = sources
    player["google_history_search"] = {
        "rounds_used": rounds_used,
        "round_limit": min(int(max_rounds), MAX_ROUNDS),
        "verified_unique_records": len(records),
        "complete": len(records) >= 10,
        "profiles_checked": len(checked_profiles),
        "errors": errors[-10:],
    }
    player["history_coverage_note"] = (
        f"{len(records)}/10 verified T20-family scorecards after {rounds_used} Google search rounds."
    )
    return player["google_history_search"]


def main(searcher=None, fetcher=None):
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        print("Google player-history search skipped: invalid target date.", file=sys.stderr)
        return 0
    if str(target.get("format") or "").upper() not in {"T20", "T20I", "IT20"}:
        print("Google player-history search skipped: target is not men's T20-family.", file=sys.stderr)
        return 0

    updated, complete, failures = 0, 0, {}
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            if not name:
                continue
            existing = _merge_records(player.get("recent_matches") or [], [], target_date)
            if len(existing) >= 10:
                continue
            try:
                result = collect_player_history(player, target_date, searcher=searcher, fetcher=fetcher)
                updated += 1
                complete += bool(result["complete"])
                print(f"Google 50-round history: {name}: {result['verified_unique_records']}/10 records after {result['rounds_used']}/50 rounds.")
            except Exception as exc:
                failures[name] = str(exc)
                print(f"Google player-history search failed for {name}: {exc}", file=sys.stderr)

    incomplete = []
    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            if name and player.get("history_status") != "complete_last_10":
                incomplete.append({
                    "team": team.get("name"), "player": name,
                    "verified_records": player.get("history_verified_records", 0),
                    "required_records": 10,
                    "rounds_used": (player.get("google_history_search") or {}).get("rounds_used", 0),
                })
    data["google_player_history_search"] = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "round_limit_per_player": MAX_ROUNDS,
        "players_processed": updated,
        "players_completed": complete,
        "players_incomplete": incomplete,
        "failures": failures,
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Google player-history search: {complete}/{updated} processed players reached 10 records; {len(incomplete)} squad members remain incomplete.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("Google player-history search failed safely: " + str(exc), file=sys.stderr)
        raise SystemExit(0)
