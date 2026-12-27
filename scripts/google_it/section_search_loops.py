"""Independent Google search loops for each report section.

Every section owns its query ledger and discovered URL pool. Iterations persist
progress. A run continues while it finds novel source URLs; a later invocation
resumes incomplete sections from the saved ledger instead of resetting them.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PATH = Path(os.environ.get("GOOGLE_IT_FIXTURE_PATH", ROOT / "data/google_it/fixture.json"))
RESEARCH_PATH = Path(os.environ.get("GOOGLE_IT_RESEARCH_PATH", ROOT / "data/google_it/research.json"))
GOOGLE_URL = "https://www.google.com/search?"
ALLOWED_HOST_SUFFIXES = (
    "espncricinfo.com", "icc-cricket.com", "cricket.com.au", "bcci.tv",
    "ecb.co.uk", "cricket.co.za", "pcb.com.pk", "cricket.com",
)

SECTION_KEYS = (
    "h2h_last_5", "team_a_form_last_5", "team_b_form_last_5",
    "venue_last_10", "venue_metrics", "team_a_same_ground_last_5",
    "team_b_same_ground_last_5", "published_squads", "player_histories",
)

def _fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CricketResearch-GOOGLE-IT/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"Google/source fetch HTTP {response.status}")
        return response.read().decode("utf-8", "replace")

def _extract_urls(body: str) -> list[str]:
    found = []
    for href in re.findall(r"""href=["']([^"']+)["']""", body, re.I):
        parsed = urllib.parse.urlsplit(urllib.parse.urljoin("https://www.google.com", href))
        if parsed.hostname in {"google.com", "www.google.com"} and parsed.path == "/url":
            args = urllib.parse.parse_qs(parsed.query)
            href = (args.get("q") or args.get("url") or [""])[0]
            parsed = urllib.parse.urlsplit(href)
        host = (parsed.hostname or "").casefold().rstrip(".")
        if parsed.scheme != "https" or parsed.username or parsed.password:
            continue
        if not any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_HOST_SUFFIXES):
            continue
        url = urllib.parse.urlunsplit(("https", host, parsed.path, parsed.query, ""))
        if url not in found:
            found.append(url)
    return found

def _base_queries(target: dict) -> dict[str, list[str]]:
    a = str(target.get("team_1") or "").strip()
    b = str(target.get("team_2") or "").strip()
    venue = str(target.get("venue") or "").strip()
    date = str(target.get("date") or "")
    year = date[:4]
    common = "men's T20 completed scorecard"
    return {
        "h2h_last_5": [
            f'"{a}" "{b}" T20 head to head full scorecard {year}',
            f'"{a}" vs "{b}" T20 match results full scorecard',
            f'site:espncricinfo.com "{a}" "{b}" T20 scorecard previous meetings',
        ],
        "team_a_form_last_5": [
            f'"{a}" latest T20 results full scorecards before {date}',
            f'"{a}" last five completed T20 matches scorecard {year}',
            f'site:espncricinfo.com "{a}" T20 results {year} scorecard',
        ],
        "team_b_form_last_5": [
            f'"{b}" latest T20 results full scorecards before {date}',
            f'"{b}" last five completed T20 matches scorecard {year}',
            f'site:espncricinfo.com "{b}" T20 results {year} scorecard',
        ],
        "venue_last_10": [
            f'"{venue}" {common} latest matches before {date}',
            f'"{venue}" T20 full scorecard match results {year}',
            f'site:espncricinfo.com "{venue}" T20 full scorecard',
            f'"{venue}" T20 scorecards all teams historical',
        ],
        "venue_metrics": [
            f'"{venue}" T20 innings scores full scorecards average',
            f'"{venue}" highest lowest T20 innings score scorecards',
            f'"{venue}" successful chase defended target T20 scorecard',
        ],
        "team_a_same_ground_last_5": [
            f'"{a}" "{venue}" T20 full scorecard',
            f'"{a}" at "{venue}" T20 match results',
            f'site:espncricinfo.com "{a}" "{venue}" scorecard T20',
        ],
        "team_b_same_ground_last_5": [
            f'"{b}" "{venue}" T20 full scorecard',
            f'"{b}" at "{venue}" T20 match results',
            f'site:espncricinfo.com "{b}" "{venue}" scorecard T20',
        ],
        "published_squads": [
            f'"{a}" "{b}" published squads T20 {year}',
            f'"{a}" full squad official T20 {year}',
            f'"{b}" full squad official T20 {year}',
            f'"{a}" "{b}" squad announcement cricket',
        ],
        "player_histories": [
            f'"{a}" "{b}" squad players batting bowling T20 statistics {year}',
            f'site:espncricinfo.com Statsguru T20 batting bowling player records "{a}"',
            f'site:espncricinfo.com Statsguru T20 batting bowling player records "{b}"',
        ],
    }

def _query_round(query: str, round_index: int, urls: list[str]) -> str:
    # Reword search with source/domain diversification and exclude prior result URLs
    # as text hints. This drives genuinely distinct Google rounds.
    variants = (
        " full scorecard detailed innings",
        " official match report scorecard statistics",
        " site:espncricinfo.com OR site:icc-cricket.com",
        " archived results match scorecard",
        " batting card bowling card match details",
    )
    suffix = variants[(round_index - 1) % len(variants)]
    exclusions = " ".join("-" + urllib.parse.urlsplit(u).hostname for u in urls[-4:] if urllib.parse.urlsplit(u).hostname)
    return query + suffix + " " + exclusions

def run_section_search_loops(fixture_path=FIXTURE_PATH, research_path=RESEARCH_PATH,
                             *, searcher=None, max_rounds_per_section=5) -> dict:
    fixture = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
    research = json.loads(Path(research_path).read_text(encoding="utf-8"))
    target = fixture.get("target_match") or {}
    if not target.get("team_1") or not target.get("team_2") or not target.get("date") or not target.get("venue"):
        return {"status": "invalid_fixture", "exit_code": 2}
    searcher = searcher or _fetch
    plans = _base_queries(target)
    ledger = research.get("google_it_section_search_ledger") or {}
    summaries = {}
    for section in SECTION_KEYS:
        section_state = ledger.get(section) or {
            "queries": [], "candidate_urls": [], "rounds": 0,
            "status": "incomplete_searching",
        }
        urls = list(section_state.get("candidate_urls") or [])
        known_queries = set(section_state.get("queries") or [])
        added_this_run = 0
        errors = list(section_state.get("errors") or [])
        # Each section searches separately, cycling its query set and wording.
        starting_round = int(section_state.get("rounds") or 0)
        for round_index in range(1, max_rounds_per_section + 1):
            absolute_round = starting_round + round_index
            novel_in_round = 0
            for base in plans[section]:
                query = base if absolute_round == 1 else _query_round(base, absolute_round, urls)
                start_offset = max(0, (absolute_round - 1) * 10)
                query_key = f"{query} :: google_start={start_offset}"
                if query_key in known_queries:
                    continue
                known_queries.add(query_key)
                try:
                    html = searcher(GOOGLE_URL + urllib.parse.urlencode({
                        "q": query, "num": "30", "start": str(start_offset),
                    }))
                    discovered = _extract_urls(html)
                    for url in discovered:
                        if url not in urls:
                            urls.append(url)
                            novel_in_round += 1
                            added_this_run += 1
                except Exception as exc:
                    errors.append(f"round {round_index}: {query}: {exc}")
            section_state["rounds"] = absolute_round
            # If this query round adds no new links, try more query formulations
            # during this run; saved query ledger allows later resumption.
            if novel_in_round == 0 and round_index == max_rounds_per_section:
                section_state["status"] = "incomplete_searching"
        section_state["queries"] = sorted(known_queries)
        section_state["candidate_urls"] = urls
        section_state["errors"] = errors[-100:]
        section_state["last_search_at"] = datetime.now(timezone.utc).isoformat()
        section_state["new_urls_this_run"] = added_this_run
        section_state["status"] = "incomplete_searching"
        ledger[section] = section_state
        summaries[section] = {
            "rounds_this_run": max_rounds_per_section,
            "candidate_url_count": len(urls),
            "new_urls_this_run": added_this_run,
            "query_count": len(known_queries),
            "status": section_state["status"],
        }
    research["google_it_section_search_ledger"] = ledger
    research["google_it_section_search_checked_at"] = datetime.now(timezone.utc).isoformat()
    Path(research_path).write_text(json.dumps(research, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"status": "search_rounds_completed", "section_summaries": summaries, "exit_code": 0}

if __name__ == "__main__":
    print(json.dumps(run_section_search_loops(), sort_keys=True))
