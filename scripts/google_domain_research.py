"""Sequential Google-only domain research engine for Setup 2.

This module queries the approved 50-domain whitelist one domain at a time,
searching every missing report section independently. Search snippets are
stored as discovery evidence only; they never become scorecards or statistics
without the existing strict validators.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

DOMAIN_FILE = Path(__file__).resolve().parents[1] / "data" / "google_research_domains.json"


def load_domains(path: Path = DOMAIN_FILE) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    domains = payload.get("domains")
    if payload.get("domain_count") != 50 or not isinstance(domains, list) or len(domains) != 50:
        raise ValueError("Google research whitelist must contain exactly 50 domains")
    if len(set(domains)) != 50 or any(not isinstance(d, str) or not d.strip() for d in domains):
        raise ValueError("Google research whitelist has duplicates or invalid domains")
    return domains


def missing_sections(research: dict) -> list[str]:
    """Conservative inventory: section remains missing until structured rows exist."""
    teams = research.get("teams") or []
    ground = research.get("ground_stats") or {}
    missing = []
    if not research.get("target_match"):
        missing.append("fixture")
    squad = research.get("squad_source") or {}
    if (squad.get("status") != "published_match_squads" or len(teams) < 2
            or any(len(team.get("players") or []) < 11 for team in teams[:2])):
        missing.append("published_squads")
    xi = research.get("official_playing_xi") or {}
    if xi.get("status") != "verified":
        missing.append("official_xi")
    if len(research.get("h2h_last_5") or []) < 5:
        missing.append("h2h_last_5")
    if len(research.get("venue_last_10_matches") or []) < 10:
        missing.append("venue_last_10")
    metric_names = (
        "average_first_innings", "average_second_innings", "highest_innings",
        "lowest_completed_innings", "highest_successful_chase", "lowest_successful_defence",
    )
    if any(ground.get(name) is None for name in metric_names):
        missing.append("ground_stats")
    form = research.get("team_last_5") or {}
    if any(len(form.get(str(team.get("name") or "")) or []) < 5 for team in teams[:2]):
        missing.append("team_last_5")
    same = (research.get("same_ground_last_5") or {}).get("by_team") or {}
    if any(len(same.get(str(team.get("name") or "")) or []) < 5 for team in teams[:2]):
        missing.append("same_ground_last_5")
    if any(len(player.get("recent_matches") or []) < 10
           for team in teams[:2] for player in (team.get("players") or [])):
        missing.append("player_histories")
    return missing


def run_sequential_domain_search(*, research: dict, query_plan: dict, searcher,
                                 research_path: Path, cache_path: Path,
                                 domain_path: Path = DOMAIN_FILE,
                                 max_domains: int = 50) -> dict:
    """Search and persist each domain's evidence immediately; no other source."""
    domains = load_domains(domain_path)[:max_domains]
    cache = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cache = {}
    evidence = list((research.get("google_search_only") or {}).get("evidence") or [])
    seen = {(item.get("section"), item.get("query"), item.get("title"), item.get("snippet"))
            for item in evidence}
    missing_register = research.get("google_missing_data_register") or {}
    domains_checked = []
    for ordinal, domain in enumerate(domains, start=1):
        gaps = missing_sections(research)
        if not gaps:
            break
        useful = 0
        for section in list(query_plan):
            # Section key matching is deliberately independent; only query missing
            # panels, while player-scoped and squad queries stay active if histories
            # or squad data remain missing.
            normalized = section.split(":", 1)[0]
            relevant = (normalized in gaps or section in gaps
                or (section.startswith("team_last_5_") and "team_last_5" in gaps)
                or (section.startswith("same_ground_last_5_") and "same_ground_last_5" in gaps)
                or (section.startswith("player:") and "player_histories" in gaps)
                or (section.startswith("published_squad:") and "published_squads" in gaps))
            if not relevant:
                continue
            for base_query in query_plan[section]:
                query = f"site:{domain} {base_query}"
                key = hashlib.sha256(query.encode("utf-8")).hexdigest()
                if key in cache:
                    rows = cache[key]
                else:
                    try:
                        rows = searcher(query)
                    except Exception as exc:
                        missing_register.setdefault(section, {})[domain] = {
                            "status": "search_error", "error": str(exc)[:240],
                            "checked_at": datetime.now(timezone.utc).isoformat(),
                        }
                        rows = []
                    cache[key] = rows
                for row in rows or []:
                    title = str(row.get("title") or "").strip()
                    snippet = str(row.get("snippet") or "").strip()
                    result_url = str(row.get("url") or "").strip()
                    if not title and not snippet:
                        continue
                    identity = (section, query, title, snippet)
                    if identity in seen:
                        continue
                    seen.add(identity)
                    useful += 1
                    evidence.append({
                        "section": section, "domain": domain, "domain_ordinal": ordinal,
                        "query": query, "title": title, "snippet": snippet,
                        "result_url": result_url, "search_engine": "Google Search",
                        "google_search_url": "https://www.google.com/search?" + urlencode({"q": query}),
                        "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    })
                missing_register.setdefault(section, {})[domain] = {
                    "status": "useful_results" if rows else "no_useful_results",
                    "result_count": len(rows or []),
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                }
                # Incremental evidence/cache/register persistence after each query.
                research["google_search_only"] = {
                    "policy": "google_search_only_sequential_50_domains",
                    "search_engine": "Google Search",
                    "domains_checked": domains_checked + [{"domain": domain, "ordinal": ordinal}],
                    "evidence": evidence,
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                }
                research["google_missing_data_register"] = missing_register
                research_path.write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\x5cn",
                                         encoding="utf-8")
                cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\x5cn",
                                      encoding="utf-8")
        domains_checked.append({"domain": domain, "ordinal": ordinal,
                                "status": "useful" if useful else "no_useful_results"})
        if not missing_sections(research):
            break
    research["google_search_only"]["domains_checked"] = domains_checked
    research["google_search_only"]["incomplete_sections"] = missing_sections(research)
    research["google_search_only"]["required_sections_complete"] = not missing_sections(research)
    research["google_missing_data_register"] = missing_register
    research_path.write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\x5cn",
                             encoding="utf-8")
    cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\x5cn",
                          encoding="utf-8")
    return {"domains_checked": domains_checked, "incomplete_sections": missing_sections(research),
            "required_sections_complete": not missing_sections(research)}
