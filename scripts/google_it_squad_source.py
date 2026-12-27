#!/usr/bin/env python3
"""Fetch and verify Google-discovered published squad pages against the exact fixture."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
FIXTURE = ROOT / "data" / "fixture.json"
MAX_BYTES = 4 * 1024 * 1024
TIMEOUT = 25
USER_AGENT = "Mozilla/5.0 (compatible; GOOGLE-IT-CricketResearch/2.0)"
ALLOWED_DOMAINS = {
    "cricbuzz.com", "espncricinfo.com", "icc-cricket.com", "bcci.tv",
    "cricket.com.au", "ecb.co.uk", "pcb.com.pk", "srilankacricket.lk",
    "nzcricket.co.nz", "bcb.gov.bd", "windiescricket.com",
    "afghanistancricketboard.com", "emiratescricket.com", "sa20.co.za",
    "iplt20.com", "thehundred.com",
}
PLAYER_PATH_MARKERS = ("/profiles/", "/cricketers/", "/player/", "/players/")


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").casefold())


def allowed_url(url: str) -> bool:
    parsed = urlparse(str(url or ""))
    host = (parsed.hostname or "").lower().removeprefix("www.").rstrip(".")
    if parsed.username or parsed.password or parsed.port not in (None, 443):
        return False
    return parsed.scheme == "https" and any(
        host == domain or host.endswith("." + domain) for domain in ALLOWED_DOMAINS
    )


class SquadPageParser(HTMLParser):
    """Capture team-labelled headings and player-profile links, not arbitrary page names."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.heading_tag = None
        self.heading_parts = []
        self.current_heading = ""
        self.anchor_href = ""
        self.anchor_parts = []
        self.anchor_fallback_parts = []
        self.anchor_name_span_seen = False
        self.anchor_in_name_span = False
        self.text_parts = []
        self.profile_rows = []
        self.title_parts = []
        self.in_title = False
        self.in_squad_section = False
        self.column_count = 0
        self.current_column = None
        self.div_stack = []
        self.team_image_alts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            is_column = self.in_squad_section and "w-1/2" in str(attrs.get("class") or "").split()
            previous = self.current_column
            self.div_stack.append((is_column, previous))
            if is_column:
                self.current_column = self.column_count
                self.column_count += 1
        elif tag == "img":
            alt = str(attrs.get("alt") or "").strip()
            if alt and not self.in_squad_section and norm(alt) not in {norm(item) for item in self.team_image_alts}:
                self.team_image_alts.append(alt)
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_tag = tag
            self.heading_parts = []
        elif tag == "title":
            self.in_title = True
            self.title_parts = []
        elif tag == "a":
            href = str(attrs.get("href") or "")
            if any(marker in href.casefold() for marker in PLAYER_PATH_MARKERS):
                self.anchor_href = href
                self.anchor_parts = []
                self.anchor_fallback_parts = []
                self.anchor_name_span_seen = False
                self.anchor_in_name_span = False
        elif tag == "span" and self.anchor_href and not self.anchor_name_span_seen:
            self.anchor_name_span_seen = True
            self.anchor_in_name_span = True

    def handle_data(self, data):
        value = " ".join(str(data or "").split())
        if not value:
            return
        self.text_parts.append(value)
        if self.heading_tag:
            self.heading_parts.append(value)
        if self.anchor_href:
            if self.anchor_in_name_span:
                self.anchor_parts.append(value)
            elif not self.anchor_name_span_seen and not self.anchor_fallback_parts:
                self.anchor_fallback_parts.append(value)
        if self.in_title:
            self.title_parts.append(value)

    def handle_endtag(self, tag):
        if self.heading_tag == tag and tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            heading = " ".join(self.heading_parts).strip()
            if heading:
                self.current_heading = heading
                if norm(heading) == "squad":
                    self.in_squad_section = True
                    self.column_count = 0
            self.heading_tag = None
            self.heading_parts = []
        elif tag == "span" and self.anchor_in_name_span:
            self.anchor_in_name_span = False
        elif tag == "a" and self.anchor_href:
            name = " ".join(self.anchor_parts or self.anchor_fallback_parts).strip()
            if name:
                self.profile_rows.append({
                    "heading": self.current_heading, "name": name,
                    "href": self.anchor_href, "column": self.current_column,
                })
            self.anchor_href = ""
            self.anchor_parts = []
            self.anchor_fallback_parts = []
            self.anchor_name_span_seen = False
            self.anchor_in_name_span = False
        elif tag == "div" and self.div_stack:
            is_column, previous = self.div_stack.pop()
            if is_column:
                self.current_column = previous
        elif tag == "title":
            self.in_title = False

    @property
    def text(self):
        return " ".join(self.text_parts)

    @property
    def title(self):
        return " ".join(self.title_parts).strip()


def date_tokens(target_date: str) -> list[str]:
    parsed = date.fromisoformat(str(target_date))
    month = parsed.strftime("%b")
    month_long = parsed.strftime("%B")
    return [
        parsed.isoformat(),
        parsed.strftime("%d %b %Y").lstrip("0"),
        parsed.strftime("%d %B %Y").lstrip("0"),
        parsed.strftime("%b %d, %Y"),
        parsed.strftime("%B %d, %Y"),
        parsed.strftime("%d/%m/%Y").lstrip("0"),
        parsed.strftime("%d-%m-%Y").lstrip("0"),
        f"{parsed.day} {month} {parsed.year}",
        f"{parsed.day} {month_long} {parsed.year}",
    ]


def fixture_page_matches(text: str, target: dict, source_url: str = "") -> tuple[bool, str]:
    folded = " ".join(text.casefold().split())
    folded_norm = norm(folded)
    teams = [str(target.get("team_1") or "").strip(), str(target.get("team_2") or "").strip()]
    for team in teams:
        if norm(team) not in folded_norm:
            return False, f"fixture team not present on source page: {team}"
    venue = str(target.get("venue") or "").strip()
    if venue:
        venue_parts = [part.strip() for part in venue.split(",") if part.strip()]
        if not all(norm(part) in folded_norm for part in venue_parts[:2]):
            return False, f"exact fixture venue not present on source page: {venue}"
    try:
        tokens = date_tokens(str(target.get("date") or ""))
    except ValueError:
        return False, "fixture date is invalid"
    date_matched = any(norm(token) in folded_norm for token in tokens)
    match_id = str(target.get("cricbuzz_match_id") or "").strip()
    source_parsed = urlparse(str(source_url))
    source_host = (source_parsed.hostname or "").casefold().removeprefix("www.")
    id_matched = bool(match_id and match_id in source_parsed.path.strip("/").split("/"))
    if match_id and source_host.endswith("cricbuzz.com") and not id_matched:
        return False, "Cricbuzz source does not carry the exact configured fixture match ID"
    if not date_matched and not id_matched:
        return False, "exact fixture date absent and exact provider match ID not present in source URL"
    competition = str(target.get("competition") or "").strip()
    if competition and norm(competition) in folded_norm:
        return True, "both teams, venue and exact date/provider match ID matched; competition corroborated"
    return True, "both teams, venue and exact date/provider match ID matched"


def extract_team_roster(parser: SquadPageParser, team: str, target: dict | None = None) -> list[str]:
    team_key = norm(team)
    rows = []
    if parser.team_image_alts and len(parser.team_image_alts) >= 2:
        target_teams = [
            str((target or {}).get("team_1") or "").strip(),
            str((target or {}).get("team_2") or "").strip(),
        ]
        if len(target_teams) == 2:
            column_for_team = {}
            for index, alt in enumerate(parser.team_image_alts[:2]):
                alt_key = norm(alt)
                matches = [candidate for candidate in target_teams
                           if alt_key and (alt_key in norm(candidate) or norm(candidate) in alt_key)]
                if len(matches) == 1:
                    column_for_team[norm(matches[0])] = index
            column = column_for_team.get(team_key)
            if column is not None:
                for row in parser.profile_rows:
                    if row.get("column") == column:
                        name = re.sub(r"\s*\([^)]*\)\s*$", "", row["name"]).strip()
                        if name and norm(name) not in {norm(existing) for existing in rows}:
                            rows.append(name)
                return rows
    for row in parser.profile_rows:
        heading = norm(row["heading"])
        if heading and (heading == team_key or team_key in heading or heading in team_key):
            name = re.sub(r"\s*\([^)]*\)\s*$", "", row["name"]).strip()
            if name and norm(name) not in {norm(existing) for existing in rows}:
                rows.append(name)
    return rows


def fetch_page(url: str) -> tuple[str, str]:
    if not allowed_url(url):
        raise ValueError("candidate URL is not HTTPS on an approved cricket source domain")
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.5",
    })
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        final_url = response.geturl()
        if not allowed_url(final_url):
            raise ValueError("source redirected outside approved cricket domains")
        content_type = str(response.headers.get("Content-Type") or "").casefold()
        if "html" not in content_type and "json" not in content_type and content_type:
            raise ValueError(f"unsupported source content type: {content_type}")
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("source page exceeds the 4 MiB safety limit")
        charset = response.headers.get_content_charset() or "utf-8"
    return final_url, raw.decode(charset, errors="replace")


def verify_candidate(candidate: dict, target: dict) -> dict:
    url = str(candidate.get("url") or "")
    team = str(candidate.get("team") or "").strip()
    expected = {norm(str(target.get("team_1") or "")), norm(str(target.get("team_2") or ""))}
    if norm(team) not in expected:
        raise ValueError("candidate team does not belong to the active fixture")
    final_url, html = fetch_page(url)
    parser = SquadPageParser()
    parser.feed(html)
    fixture_ok, fixture_reason = fixture_page_matches(parser.text + " " + parser.title, target, final_url)
    if not fixture_ok:
        raise ValueError(fixture_reason)
    roster = extract_team_roster(parser, team, target)
    if not 11 <= len(roster) <= 30:
        raise ValueError(f"team-labelled player profile links found {len(roster)}/11-30")
    return {
        "team": team,
        "fixture_key": "|".join([str(target.get("team_1") or ""), str(target.get("team_2") or ""), str(target.get("date") or ""), str(target.get("venue") or "")]),
        "players": roster,
        "source_url": final_url,
        "page_title": parser.title,
        "fixture_match": fixture_reason,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "content_sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
        "status": "verified_published_squad",
    }


def apply_verified_squads(data: dict, verified: dict[str, dict]) -> dict:
    target = data.get("target_match") or {}
    teams = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    if len(verified) != 2 or any(team not in verified for team in teams):
        return data
    all_names = [norm(name) for team in teams for name in verified[team]["players"]]
    if len(all_names) != len(set(all_names)):
        raise ValueError("verified squad pages contain duplicate player identities across the two teams")
    fixture_key = "|".join([str(target.get("team_1") or ""), str(target.get("team_2") or ""), str(target.get("date") or ""), str(target.get("venue") or "")])
    if any(str(verified[team].get("fixture_key") or "") != fixture_key for team in teams):
        raise ValueError("verified squad evidence is not bound to the active fixture identity")
    prior = {team: row for team, row in (data.get("google_verified_squad_sources") or {}).items()
             if str(row.get("fixture_key") or "") == fixture_key}
    prior.update(verified)
    data["google_verified_squad_sources"] = prior
    data["google_verified_squads"] = {
        team: verified[team]["players"] for team in teams
    }
    data["google_squad_verification_status"] = "complete"
    data["google_squad_verified_at"] = datetime.now(timezone.utc).isoformat()
    return data


def seed_fixture_squad_source_candidates(data: dict, fixture: dict) -> dict:
    """Treat configured URLs as candidates too; never trust fixture roster names without fetching."""
    target = data.get("target_match") or {}
    teams = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    fixture_target = fixture.get("target_match") or {}
    key = "|".join([teams[0], teams[1], str(target.get("date") or ""), str(target.get("venue") or "")])
    common = str(fixture.get("squad_source") or fixture_target.get("cricbuzz_squad_url") or "").strip()
    team_sources = fixture.get("squad_sources") or {}
    candidates = list(data.get("google_squad_source_candidates") or [])
    seen = {
        (str(item.get("team") or ""), str(item.get("url") or ""), str(item.get("fixture_key") or ""))
        for item in candidates if isinstance(item, dict)
    }
    for team in teams:
        url = str(team_sources.get(team) or common).strip()
        if not url:
            continue
        identity = (team, url, key)
        if identity not in seen:
            candidates.append({
                "team": team, "url": url, "query": "fixture-configured squad source",
                "fixture_key": key, "discovered_at": datetime.now(timezone.utc).isoformat(),
                "status": "candidate_not_verified",
            })
            seen.add(identity)
    data["google_squad_source_candidates"] = candidates[-100:]
    return data


def verify_google_squad_candidates(data: dict) -> dict:
    target = data.get("target_match") or {}
    candidates = data.get("google_squad_source_candidates") or []
    fixture_key = "|".join([str(target.get("team_1") or ""), str(target.get("team_2") or ""), str(target.get("date") or ""), str(target.get("venue") or "")])
    verified = {team: row for team, row in (data.get("google_verified_squad_sources") or {}).items()
                if str(row.get("fixture_key") or "") == fixture_key}
    expected_teams = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    for team in expected_teams:
        if team in verified and verified[team].get("status") == "verified_published_squad":
            continue
        for candidate in candidates:
            if str(candidate.get("team") or "") != team:
                continue
            try:
                if str(candidate.get("fixture_key") or "") != fixture_key:
                    continue
                accepted = verify_candidate(candidate, target)
                accepted["verification"] = {
                    "status": "verified_published_squad",
                    "source_url": accepted["source_url"],
                    "retrieved_at": accepted["retrieved_at"],
                    "content_sha256": accepted["content_sha256"],
                    "fixture_match": accepted["fixture_match"],
                }
                verified[team] = accepted
                candidate["status"] = "verified_published_squad"
                candidate["verification"] = {
                    "source_url": accepted["source_url"],
                    "retrieved_at": accepted["retrieved_at"],
                    "content_sha256": accepted["content_sha256"],
                    "fixture_match": accepted["fixture_match"],
                }
                break
            except Exception as exc:
                candidate["status"] = "rejected"
                candidate["rejection_reason"] = str(exc)
                candidate["last_checked_at"] = datetime.now(timezone.utc).isoformat()
    if all(team in verified for team in expected_teams):
        data = apply_verified_squads(data, verified)
    else:
        # Preserve independently verified team evidence while the other team
        # continues searching; never expose a partial roster as complete.
        data["google_verified_squad_sources"] = verified
        data["google_verified_squads"] = {
            team: verified[team]["players"] for team in expected_teams if team in verified
        }
        data["google_squad_verification_status"] = "pending"
        data["google_squad_missing_teams"] = [team for team in expected_teams if team not in verified]
    data["google_squad_source_candidates"] = candidates[-100:]
    return data


def main() -> int:
    try:
        data = json.loads(DATA.read_text(encoding="utf-8"))
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"GOOGLE IT squad verifier cannot read fixture/research data: {exc}")
    data = seed_fixture_squad_source_candidates(data, fixture)
    updated = verify_google_squad_candidates(data)
    DATA.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    status = updated.get("google_squad_verification_status")
    if status != "complete":
        print("GOOGLE IT published squads remain pending: " + ", ".join(updated.get("google_squad_missing_teams") or []))
        return 1
    print("GOOGLE IT verified both published squads from exact-fixture source pages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
