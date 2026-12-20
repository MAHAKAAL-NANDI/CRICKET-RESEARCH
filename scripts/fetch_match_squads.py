#!/usr/bin/env python3
"""Discover the next fixture and provider-published squads from Cricbuzz public pages.

This collector uses no API key. It selects the earliest future fixture from the
official public schedule, verifies kickoff on that fixture's match-centre page,
and imports only squads explicitly published on that same match centre. It never
reuses stale fixture or squad data when a source is missing or malformed.
"""
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"
SCHEDULE_URL = "https://m.cricbuzz.com/cricket-schedule/upcoming-series/all"
BASE = "https://m.cricbuzz.com"
UA = "Mozilla/5.0 (compatible; NandiCricketResearch/2.0)"


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.links = []
        self._link = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and (attrs.get("href", "").startswith("/live-cricket-scores/")
                          or "live-cricket-scores/" in attrs.get("href", "")):
            self._link = {"href": attrs.get("href", ""), "title": attrs.get("title", ""), "parts": []}

    def handle_endtag(self, tag):
        if tag == "a" and self._link is not None:
            self._link["text"] = " ".join(" ".join(self._link.pop("parts")).split())
            self.links.append(self._link)
            self._link = None

    def handle_data(self, data):
        value = data.strip()
        if value:
            self.parts.append(value)
            if self._link is not None:
                self._link["parts"].append(value)


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError("Cricbuzz returned HTTP " + str(response.status))
            return response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError("Cricbuzz HTTP " + str(exc.code) + " for " + url) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("Cricbuzz source unavailable for " + url + ": " + str(exc)) from exc


def parse_page(html):
    parser = PageText()
    parser.feed(html)
    return parser


def parse_match_date(text, now):
    match = re.search(r"Match starts at\s+([A-Z][a-z]{2}\s+\d{1,2}),\s*(\d{1,2}:\d{2})\s*GMT", text)
    if not match:
        raise RuntimeError("Match centre does not expose a verifiable GMT kickoff timestamp.")
    month_day, clock = match.groups()
    candidates = []
    for year in (now.year - 1, now.year, now.year + 1):
        try:
            candidates.append(datetime.strptime(f"{month_day} {year} {clock}", "%b %d %Y %H:%M").replace(tzinfo=timezone.utc))
        except ValueError:
            continue
    future = [value for value in candidates if value > now - timedelta(hours=12)]
    if not future:
        raise RuntimeError("Could not resolve match-centre kickoff year safely.")
    return min(future, key=lambda value: abs((value - now).total_seconds()))


def parse_squads(text, team_names):
    marker = re.search(r"Squads\s*:", text, re.IGNORECASE)
    if not marker:
        raise RuntimeError("Match centre has not published a squads section.")
    section = text[marker.end():]
    section = section.split("FEATURED VIDEOS", 1)[0].split("LATEST NEWS", 1)[0]
    result = []
    for index, team_name in enumerate(team_names):
        found = re.search(re.escape(team_name) + r"\s+Squad\s*:\s*", section, re.IGNORECASE)
        if not found:
            raise RuntimeError("No published squad found for " + team_name + ".")
        end = len(section)
        # Match-centre pages can repeat the first team's squad block after
        # the second team's block. Bound each squad at the next occurrence of
        # either fixture team's squad heading, regardless of team order.
        for next_team in team_names:
            if next_team.casefold() == team_name.casefold():
                continue
            next_found = re.search(re.escape(next_team) + r"\s+Squad\s*:\s*",
                                   section[found.end():], re.IGNORECASE)
            if next_found:
                candidate_end = found.end() + next_found.start()
                end = min(end, candidate_end)
        names = [part.strip(" .") for part in section[found.end():end].split(",") if part.strip(" .")]
        clean = []
        seen = set()
        for name in names:
            key = name.casefold()
            if key not in seen and len(name) < 80:
                seen.add(key)
                clean.append(name)
        if not clean:
            raise RuntimeError("Published squad for " + team_name + " is empty.")
        result.append(clean)
    return result


def main():
    now = datetime.now(timezone.utc)
    schedule_html = fetch(SCHEDULE_URL)
    schedule = parse_page(schedule_html)
    candidates = []
    for link in schedule.links:
        title = link["title"].strip()
        href = link["href"].strip()
        if not title or " vs " not in title.casefold() or not href:
            continue
        if href.startswith("http"):
            url = href
        else:
            url = BASE + (href if href.startswith("/") else "/" + href)
        # Skip duplicate links and cards without a canonical Cricbuzz match-centre URL.
        if not re.search(r"/live-cricket-scores/\d+/", url):
            continue
        candidates.append((title, url))
    if not candidates:
        raise RuntimeError("Official Cricbuzz schedule contained no parseable match-centre fixtures.")

    seen_urls = set()
    verified = []
    for title, url in candidates:
        if url in seen_urls:
            continue
        seen_urls.add(url)
        detail_html = fetch(url)
        detail = parse_page(detail_html)
        detail_text = " ".join(detail.parts)
        kickoff = parse_match_date(detail_text, now)
        if kickoff <= now:
            continue
        teams = re.split(r"\s+vs\s+", title.split(",")[0], maxsplit=1, flags=re.IGNORECASE)
        if len(teams) != 2 or not all(team.strip() for team in teams):
            continue
        teams = [team.strip() for team in teams]
        try:
            squads = parse_squads(detail_text, teams)
        except RuntimeError:
            # A fixture can be valid before squads are published. Keep searching
            # for the next future fixture with published squads, never stale data.
            continue
        verified.append((kickoff, title, url, detail_text, teams, squads))
    if not verified:
        raise RuntimeError("No future fixture with a verifiable kickoff and two published squads was found; refusing stale-data fallback.")

    kickoff, title, source_url, detail_text, team_names, squads = min(verified, key=lambda row: row[0])
    venue_match = re.search(r"Venue:\s*(.*?)(?:\s+Date & Time:|\s+Start Time|\s+Squads:|$)", detail_text)
    venue = venue_match.group(1).strip() if venue_match else "Venue not published"
    competition = title.split(",")[-1].strip() if "," in title else "Competition not published"
    local_kickoff = kickoff.astimezone(ZoneInfo("Asia/Kolkata"))
    match_date = local_kickoff.date().isoformat()
    match_key = "|".join(team_names + [match_date])
    data = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {}
    old_xi = data.get("official_playing_xi") or {}
    if old_xi.get("target_match_key") != match_key:
        data["official_playing_xi"] = {
            "status": "unconfirmed", "target_match_key": match_key,
            "source": None, "teams": {},
            "retrieval_provider": "Awaiting independently verified official XI"
        }
    data["target_match"] = {
        "team_1": team_names[0], "team_2": team_names[1],
        "date": match_date, "time": local_kickoff.strftime("%H:%M IST"),
        "venue": venue, "competition": competition,
        "format": "", "cricbuzz_match_url": source_url,
        "sources": [source_url, SCHEDULE_URL]
    }
    data["teams"] = [
        {"name": team_names[index],
         "players": [{"name": name, "role": "Unspecified", "recent_matches": [],
                      "history_required_records": 10,
                      "squad_source": "Cricbuzz published match-centre squad"}
                     for name in squads[index]],
         "squad_source": "Cricbuzz published match-centre squad",
         "squad_checked_at": now.isoformat()}
        for index in range(2)
    ]
    data["squad_source"] = {
        "source": source_url, "schedule_source": SCHEDULE_URL,
        "status": "published_match_squads", "fixture_key": match_key,
        "checked_at": now.isoformat(),
        "note": "Cricbuzz match-centre published squads; not official playing XI. XI confirmation remains separately gated."
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Selected next fixture: " + " vs ".join(team_names) + " on " + match_date)
    print("Verified published squad sizes: " + ", ".join(str(len(team)) for team in squads))
    print("Official XI remains unconfirmed until independently verified.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print("Dynamic fixture/squad discovery blocked safely: " + str(exc), file=sys.stderr)
        sys.exit(1)
