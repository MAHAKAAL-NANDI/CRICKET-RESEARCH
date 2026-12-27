#!/usr/bin/env python3
"""Run independent Google gap-fill searches until every GOOGLE IT section passes.

The initial configured-source collection happens in research-only.yml before this
script starts. This script does not route sources or combine collectors: it calls
the section-specific Google search entry point only for sections still incomplete.
"""
from __future__ import annotations

import html
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse, urlsplit

try:
    from google_it_bridge import run_bridge, _AnchorParser, _google_search_html
    from validate_research_ready import validate_player_history_coverage, validate_ground_stats
    from validate_squad_preview import main as validate_all_sections
except ModuleNotFoundError:
    from scripts.google_it_bridge import run_bridge, _AnchorParser, _google_search_html
    from scripts.validate_research_ready import validate_player_history_coverage, validate_ground_stats
    from scripts.validate_squad_preview import main as validate_all_sections

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
SECTIONS = ("h2h", "team_form", "venue", "same_ground", "ground_metrics", "squads", "player_histories")
SEARCHABLE_MATCH_SECTIONS = {"h2h", "team_form", "venue", "same_ground", "ground_metrics"}


def _valid_squad(data: dict) -> bool:
    target = data.get("target_match") or {}
    expected = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    squad = data.get("squad_source") or {}
    key = "|".join(expected + [str(target.get("date") or "")])
    teams = data.get("teams") or []
    published = data.get("published_squads") or {}
    published_teams = published.get("teams") or {}
    published_sources = published.get("sources") or {}
    published_verification = published.get("verification") or {}
    if (squad.get("fixture_key") != key or squad.get("status") != "published_match_squads"
            or published.get("fixture_key") != key or published.get("status") != "published_match_squads"
            or len(teams) != 2):
        return False
    for index, team in enumerate(teams):
        name = expected[index]
        if str(team.get("name") or "") != name:
            return False
        players = team.get("players") or []
        names = [str(p.get("name") or "").strip().casefold() for p in players if isinstance(p, dict)]
        roster = [str(value).strip().casefold() for value in published_teams.get(name, [])]
        source_url = str(published_sources.get(name) or "")
        if not 11 <= len(names) <= 30 or len(set(names)) != len(names):
            return False
        if names != [value for value in roster if value]:
            return False
        if not source_url.startswith("https://"):
            return False
        evidence = published_verification.get(name) or {}
        if evidence.get("status") != "verified_published_squad":
            return False
    return True


def _valid_player_histories(data: dict) -> bool:
    teams = data.get("teams") or []
    if len(teams) != 2:
        return False
    for team in teams:
        players = team.get("players") or []
        if not players:
            return False
        for player in players:
            if not isinstance(player, dict):
                return False
            ok, _ = validate_player_history_coverage(player)
            if not ok:
                return False
            if player.get("history_status") not in {"complete_last_10", "complete_career_under_10"}:
                return False
            records = player.get("recent_matches") or []
            if not records or any(not (isinstance(row.get("batting"), dict) and row["batting"]
                                       and isinstance(row.get("bowling"), dict) and row["bowling"])
                                  for row in records if isinstance(row, dict)):
                return False
    return True


def unwrap_google_result_url(href: str) -> str:
    value = html.unescape(str(href or "")).strip()
    parsed = urlsplit(value)
    host = (parsed.hostname or "").casefold().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("google.") or host in {"google.com", "google.co.uk", "google.co.in"}:
        if parsed.path == "/url":
            query = parse_qs(parsed.query)
            value = (query.get("q") or query.get("url") or [""])[0]
    elif not parsed.scheme and not parsed.netloc:
        value = urljoin("https://www.google.com", value)
        parsed = urlsplit(value)
        if parsed.path == "/url":
            query = parse_qs(parsed.query)
            value = (query.get("q") or query.get("url") or [""])[0]
    return value


def discover_squad_source_candidates(data: dict, search_round: int) -> dict:
    """Run squad-section Google discovery; URLs remain unverified candidates."""
    target = data.get("target_match") or {}
    teams = [str(target.get("team_1") or "").strip(), str(target.get("team_2") or "").strip()]
    if not all(teams):
        return data
    year = str(target.get("date") or "")[:4]
    try:
        search_year = str(max(2003, int(year) - (max(0, int(search_round)) // 6)))
    except ValueError:
        search_year = year
    phrases = ("official squad", "published squad", "full squad", "match squads", "players list", "team squad")
    phrase = phrases[max(0, int(search_round)) % len(phrases)]
    allowed_domains = (
        "cricbuzz.com", "espncricinfo.com", "icc-cricket.com", "bcci.tv",
        "cricket.com.au", "ecb.co.uk", "pcb.com.pk", "srilankacricket.lk",
        "nzcricket.co.nz", "bcb.gov.bd", "windiescricket.com",
        "afghanistancricketboard.com", "emiratescricket.com", "sa20.co.za",
        "iplt20.com", "thehundred.com",
    )
    candidates = list(data.get("google_squad_source_candidates") or [])
    active_fixture_key = "|".join([teams[0], teams[1], str(target.get("date") or ""), str(target.get("venue") or "")])
    seen = {(str(item.get("team") or ""), str(item.get("url") or ""), str(item.get("fixture_key") or ""))
            for item in candidates if isinstance(item, dict)}
    for team, opponent in ((teams[0], teams[1]), (teams[1], teams[0])):
        queries = (
            f'"{team}" "{opponent}" "{target.get("competition") or ""}" "{phrase}" T20 {search_year}',
            f'site:cricbuzz.com/cricket-match-squads "{team}" "{opponent}" {phrase} {search_year}',
            f'site:espncricinfo.com "{team}" "{opponent}" squad T20 {search_year}',
        )
        for query in queries:
            try:
                body = _google_search_html(query)
                parser = _AnchorParser()
                parser.feed(body)
                for raw_href in parser.links:
                    href = unwrap_google_result_url(raw_href)
                    parsed = urlparse(href)
                    host = (parsed.hostname or "").lower().removeprefix("www.")
                    if parsed.scheme != "https" or not any(host == domain or host.endswith("." + domain) for domain in allowed_domains):
                        continue
                    candidate_key = (team, href, active_fixture_key)
                    if candidate_key not in seen:
                        seen.add(candidate_key)
                        candidates.append({
                            "team": team, "url": href, "query": query,
                            "fixture_key": "|".join([teams[0], teams[1], str(target.get("date") or ""), str(target.get("venue") or "")]),
                            "discovered_at": datetime.now(timezone.utc).isoformat(),
                            "status": "candidate_not_verified",
                        })
            except Exception as exc:
                print(f"Google squad-source discovery failed for {team}: {exc}", flush=True)
    data["google_squad_source_candidates"] = candidates[-100:]
    data["google_squad_discovery_checked_at"] = datetime.now(timezone.utc).isoformat()
    return data


def section_completeness(data: dict) -> dict[str, bool]:
    target = data.get("target_match") or {}
    teams = [str(target.get("team_1") or ""), str(target.get("team_2") or "")]
    h2h = data.get("h2h_last_5") or []
    form = data.get("team_last_5") or {}
    venue = data.get("venue_last_10_matches") or []
    same = data.get("same_ground_last_5") or {}
    same_by_team = same.get("by_team") or {}
    coverage = same.get("coverage_by_team") or {}
    same_ok = bool(same.get("verified") is True and same.get("coverage_complete") is True
                   and str(same.get("coverage_source_url") or "").startswith("https://"))
    if same_ok:
        for team in teams:
            rows = same_by_team.get(team) or []
            count = coverage.get(team)
            if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 5 or len(rows) != count:
                same_ok = False
                break
    metrics_ok, _ = validate_ground_stats(venue, data.get("ground_stats") or {})
    return {
        "h2h": len(h2h) >= 5,
        "team_form": len(teams) == 2 and all(len(form.get(team) or []) >= 5 for team in teams),
        "venue": len(venue) >= 10,
        "same_ground": same_ok,
        "ground_metrics": metrics_ok,
        "squads": _valid_squad(data),
        "player_histories": _valid_player_histories(data),
    }


def runtime_budget_exhausted(started_at: float, max_runtime_seconds: int, now: float | None = None) -> bool:
    return bool(max_runtime_seconds > 0 and (time.monotonic() if now is None else now) - started_at >= max_runtime_seconds)


def run_gap_fill(*, sleep_seconds: int = 20) -> int:
    started_at = time.monotonic()
    try:
        max_runtime_seconds = max(0, int(os.getenv("GOOGLE_IT_MAX_RUNTIME_SECONDS", "0")))
    except (TypeError, ValueError):
        max_runtime_seconds = 0
    try:
        initial = json.loads(DATA.read_text(encoding="utf-8"))
        search_round = max(0, int(initial.get("google_it_search_round") or 0))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        search_round = 0
    while True:
        try:
            data = json.loads(DATA.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"GOOGLE IT cannot read research data: {exc}")
            return 2
        status = section_completeness(data)
        pending = [name for name in SECTIONS if not status[name]]
        print(f"Google gap-fill round {search_round + 1}; incomplete sections: {pending or 'none'}", flush=True)
        if not pending:
            try:
                validate_all_sections()
            except SystemExit as exc:
                print(f"Final correction/completeness audit still fails; continue independent section searches: {exc}", flush=True)
                pending = list(SECTIONS)
            else:
                print("GOOGLE IT all sections passed the final completeness and correction audit.", flush=True)
                return 0

        for section in pending:
            if section in SEARCHABLE_MATCH_SECTIONS:
                try:
                    result = run_bridge(section=section, search_round=search_round)
                    print(f"Google section {section}: {result}", flush=True)
                    if section in {"venue", "ground_metrics"}:
                        try:
                            from scripts.fetch_google_discovered_venue import main as google_venue_main
                            google_venue_main()
                        except Exception as exc:
                            print(f"Additional Google venue discovery failed; next round will retry: {exc}", flush=True)
                except Exception as exc:
                    print(f"Google section {section} search failed; next round will retry: {exc}", flush=True)
            elif section == "player_histories":
                # Statsguru performs an individual Google profile lookup for each
                # player's batting and bowling histories, even when another source supplied the player ID.
                try:
                    try:
                        from fetch_espncricinfo_statsguru_direct import main as stats_guru_main
                    except ModuleNotFoundError:
                        from scripts.fetch_espncricinfo_statsguru_direct import main as stats_guru_main
                    stats_guru_main()
                except Exception as exc:
                    print(f"Google player-history discovery failed; next round will retry: {exc}", flush=True)
            elif section == "squads":
                # Search Google independently for each team's published squad
                # sources. Candidate links are not evidence until fetched,
                # parsed and roster identity is verified.
                try:
                    current = json.loads(DATA.read_text(encoding="utf-8"))
                    current = discover_squad_source_candidates(current, search_round)
                    DATA.write_text(json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                except Exception as exc:
                    print(f"Google squad-source discovery failed; next round will retry: {exc}", flush=True)
                try:
                    try:
                        from google_it_squad_source import main as verify_squads_main
                    except ModuleNotFoundError:
                        from scripts.google_it_squad_source import main as verify_squads_main
                    verify_squads_main()
                except Exception as exc:
                    print(f"Google-discovered squad-page verification failed; next round will retry: {exc}", flush=True)
                try:
                    try:
                        from fetch_match_squads import main as squad_main
                    except ModuleNotFoundError:
                        from scripts.fetch_match_squads import main as squad_main
                    squad_main()
                except Exception as exc:
                    print(f"Published-squad source retry failed; next round will retry: {exc}", flush=True)
        # Persist the search cursor and partial evidence after each cycle so a
        # runner interruption resumes from the next query expansion, not round 0.
        try:
            latest = json.loads(DATA.read_text(encoding="utf-8"))
            latest["google_it_search_round"] = search_round + 1
            latest["google_it_search_round_updated_at"] = datetime.now(timezone.utc).isoformat()
            DATA.write_text(json.dumps(latest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            branch_name = os.getenv("GITHUB_REF_NAME", "").strip()
            if branch_name:
                env = os.environ.copy()
                env["PERSIST_BRANCH"] = branch_name
                subprocess.run(
                    [sys.executable, str(ROOT / "scripts" / "persist_research_data.py")],
                    cwd=ROOT, env=env, check=False,
                )
        except Exception as exc:
            print(f"Could not persist the Google search cursor this cycle: {exc}", flush=True)
        search_round += 1
        if runtime_budget_exhausted(started_at, max_runtime_seconds):
            print("GOOGLE IT runner time budget reached; evidence and search cursor saved for automatic continuation.", flush=True)
            return 75
        time.sleep(max(1, int(sleep_seconds)))


if __name__ == "__main__":
    raise SystemExit(run_gap_fill())
