#!/usr/bin/env python3
"""Google-led published-squad discovery for the isolated GOOGLE IT setup.

Google is used only to discover URLs. Squad names are accepted from retrieved
source pages with source provenance; snippets are never used as roster evidence.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PATH = Path(os.environ.get("GOOGLE_IT_FIXTURE_PATH", ROOT / "data/google_it/fixture.json"))
RESEARCH_PATH = Path(os.environ.get("GOOGLE_IT_RESEARCH_PATH", ROOT / "data/google_it/research.json"))
GOOGLE = "https://www.google.com/search?"
ALLOWED_HOSTS = {
    "icc-cricket.com", "www.icc-cricket.com", "espncricinfo.com",
    "www.espncricinfo.com", "cricket.com.au", "www.cricket.com.au",
    "bcci.tv", "www.bcci.tv", "ecb.co.uk", "www.ecb.co.uk",
    "cricket.co.za", "www.cricket.co.za", "pcb.com.pk", "www.pcb.com.pk",
    "cricket.com", "www.cricket.com", "bbl.com.au", "www.bbl.com.au",
}

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text = []
        self.links = []
        self._anchor = None
        self._anchor_text = []
        self._list_depth = 0
        self.list_items = []
        self._li = None
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self._anchor = attrs.get("href", "")
            self._anchor_text = []
        if tag in ("ul", "ol"):
            self._list_depth += 1
        if tag == "li" and self._list_depth:
            self._li = []
    def handle_data(self, data):
        cleaned = " ".join(str(data).split())
        if not cleaned:
            return
        self.text.append(cleaned)
        if self._anchor is not None:
            self._anchor_text.append(cleaned)
        if self._li is not None:
            self._li.append(cleaned)
    def handle_endtag(self, tag):
        if tag == "a" and self._anchor is not None:
            self.links.append((self._anchor, " ".join(self._anchor_text)))
            self._anchor = None
            self._anchor_text = []
        if tag == "li" and self._li is not None:
            value = " ".join(self._li).strip()
            if value:
                self.list_items.append(value)
            self._li = None
        if tag in ("ul", "ol") and self._list_depth:
            self._list_depth -= 1

def _fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CricketResearch-GOOGLE-IT/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} for {url}")
        return response.read().decode("utf-8", "replace")

def _google_urls(query: str, searcher=None) -> list[str]:
    searcher = searcher or _fetch
    body = searcher(GOOGLE + urllib.parse.urlencode({"q": query, "num": "20"}))
    parser = PageParser()
    parser.feed(body)
    urls = []
    for href, _label in parser.links:
        parsed = urllib.parse.urlsplit(urllib.parse.urljoin("https://www.google.com", href))
        if parsed.hostname in {"google.com", "www.google.com"} and parsed.path == "/url":
            params = urllib.parse.parse_qs(parsed.query)
            href = (params.get("q") or params.get("url") or [""])[0]
            parsed = urllib.parse.urlsplit(href)
        host = (parsed.hostname or "").casefold().rstrip(".")
        if parsed.scheme == "https" and host in ALLOWED_HOSTS and parsed.username is None:
            canonical = urllib.parse.urlunsplit(("https", host, parsed.path, parsed.query, ""))
            if canonical not in urls:
                urls.append(canonical)
    return urls

def _normalize_player(value: str) -> str:
    value = re.sub(r"\([^)]*(?:captain|wk|wicket.?keeper|reserve)[^)]*\)", "", value, flags=re.I)
    value = re.sub(r"\b(?:captain|vice.?captain|wicket.?keeper|wk|reserve|injury replacement)\b", "", value, flags=re.I)
    value = re.sub(r"\s+", " ", value).strip(" ,;:-")
    # Require a plausible personal name; keep original display capitalization.
    if not re.fullmatch(r"[A-Z][A-Za-z.'’ -]{1,60}", value):
        return ""
    if len(value.split()) < 2 or value.casefold() in {"playing eleven", "full squad", "team squad"}:
        return ""
    return value

def _extract_names(parser: PageParser, team: str) -> list[str]:
    # Roster list entries are the strongest page-local structure. If a list
    # yields a squad-sized set, return it alone: mixing in all page text would
    # promote headlines (e.g. "Team Beta full squad announcement") to players.
    def extract(candidates: list[str]) -> list[str]:
        names, seen = [], set()
        for raw in candidates:
            raw = re.sub(r"^[\d.)\-•]+\s*", "", raw)
            name = _normalize_player(raw)
            key = " ".join(name.casefold().split())
            if name and key not in seen:
                seen.add(key)
                names.append(name)
        return names

    list_names = extract(parser.list_items)
    if len(list_names) >= 11:
        return list_names

    # Fallback only when the structured list is absent/inadequate. Avoid
    # blending fallback text with a valid list roster.
    return extract(parser.text)

def collect_published_squads(fixture_path=FIXTURE_PATH, research_path=RESEARCH_PATH,
                             *, searcher=None, fetcher=None) -> dict:
    fixture = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
    research = json.loads(Path(research_path).read_text(encoding="utf-8"))
    target = fixture.get("target_match") or {}
    teams = [str(target.get("team_1") or "").strip(), str(target.get("team_2") or "").strip()]
    if not all(teams):
        return {"status": "invalid_fixture_teams", "exit_code": 2}
    fetcher = fetcher or _fetch
    stored = research.get("published_squads") or {}
    evidence = research.get("google_it_squad_evidence") or {}
    section_ledger = research.get("google_it_section_search_ledger") or {}
    section_squad_urls = (
        (section_ledger.get("published_squads") or {}).get("candidate_urls") or []
    )
    report = {}
    for team in teams:
        prior = stored.get(team) if isinstance(stored, dict) else None
        if isinstance(prior, dict) and prior.get("verified") is True and prior.get("players"):
            report[team] = prior
            continue
        queries = [
            f'"{team}" full squad T20 {target.get("date", "")[:4]}',
            f'"{team}" published squad cricket {target.get("date", "")[:4]}',
            f'"{team}" squad announcement site:icc-cricket.com OR site:espncricinfo.com',
            f'"{team}" squad announcement cricket official',
        ]
        urls, errors = [], []
        for candidate_url in section_squad_urls:
            parsed = urllib.parse.urlsplit(str(candidate_url or ""))
            host = (parsed.hostname or "").casefold().rstrip(".")
            if parsed.scheme == "https" and host in ALLOWED_HOSTS and candidate_url not in urls:
                urls.append(candidate_url)
        for query in queries:
            try:
                for url in _google_urls(query, searcher=searcher):
                    if url not in urls:
                        urls.append(url)
            except Exception as exc:
                errors.append(f"Google query error: {exc}")
        candidates = []
        for url in urls[:30]:
            try:
                body = fetcher(url)
                parser = PageParser()
                parser.feed(body)
                page_text = " ".join(parser.text).casefold()
                if team.casefold() not in page_text or not re.search(r"\b(squad|players|team announcement|named)\b", page_text):
                    continue
                names = _extract_names(parser, team)
                if len(names) < 11:
                    continue
                candidates.append({
                    "team": team, "players": names, "source_url": url,
                    "source_host": urllib.parse.urlsplit(url).hostname,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    "extraction_method": "roster-list-or-page-lines",
                    "verified": False,
                    "verification_status": "candidate_requires_independent_roster_verification",
                })
            except Exception as exc:
                errors.append(f"{url}: {exc}")
        # Candidate selection alone never marks a squad verified. It stores the
        # best source record while the section gate remains closed.
        best = max(candidates, key=lambda item: len(item["players"]), default=None)
        if best:
            report[team] = best
        else:
            report[team] = {
                "team": team, "players": [], "verified": False,
                "verification_status": "incomplete_searching",
                "candidate_urls": urls, "errors": errors,
            }
        evidence[team] = {
            "queries": queries, "candidate_urls": urls,
            "retrieved_candidate_count": len(candidates),
            "errors": errors, "checked_at": datetime.now(timezone.utc).isoformat(),
        }
    # Feed discovered roster names into the isolated research team's player
    # collection input. Candidate rosters stay explicitly unverified; this is
    # a discovery bridge, not a verification shortcut. Preserve any prior
    # player history/metadata while adding missing roster names.
    research_teams = research.get("teams")
    if not isinstance(research_teams, list):
        research_teams = []
    for team_name in teams:
        squad = report.get(team_name) or {}
        roster = squad.get("players") or []
        team_record = next(
            (item for item in research_teams
             if isinstance(item, dict)
             and str(item.get("name") or item.get("team") or "").strip().casefold()
                 == team_name.casefold()),
            None,
        )
        if team_record is None:
            team_record = {"name": team_name, "players": []}
            research_teams.append(team_record)
        prior_players = team_record.get("players")
        if not isinstance(prior_players, list):
            prior_players = []
        by_name = {
            " ".join(str(item.get("name") or "").casefold().split()): item
            for item in prior_players if isinstance(item, dict) and item.get("name")
        }
        for roster_player in roster:
            player_name = str(
                roster_player.get("name") if isinstance(roster_player, dict)
                else roster_player or ""
            ).strip()
            if not player_name:
                continue
            key = " ".join(player_name.casefold().split())
            if key not in by_name:
                player_record = {
                    "name": player_name,
                    "history_required_records": 10,
                    "history_status": "incomplete_searching",
                    "published_squad_source_url": squad.get("source_url") or "",
                    "published_squad_verified": squad.get("verified") is True,
                }
                prior_players.append(player_record)
                by_name[key] = player_record
            else:
                existing_player = by_name[key]
                existing_player.setdefault("history_required_records", 10)
                existing_player["published_squad_source_url"] = (
                    existing_player.get("published_squad_source_url")
                    or squad.get("source_url") or ""
                )
                existing_player["published_squad_verified"] = (
                    squad.get("verified") is True
                )
        team_record["players"] = prior_players
    research["teams"] = research_teams
    research["published_squads"] = report
    research["google_it_squad_evidence"] = evidence
    research["google_it_published_squad_status"] = (
        "complete_verified" if all(report[t].get("verified") is True for t in teams)
        else "incomplete_searching"
    )
    Path(research_path).write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "status": research["google_it_published_squad_status"],
        "team_player_counts": {team: len(report[team].get("players") or []) for team in teams},
        "exit_code": 0 if research["google_it_published_squad_status"] == "complete_verified" else 1,
    }

if __name__ == "__main__":
    print(json.dumps(collect_published_squads(), sort_keys=True))
