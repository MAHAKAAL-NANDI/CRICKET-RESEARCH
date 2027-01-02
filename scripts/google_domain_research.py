#!/usr/bin/env python3
"""Safe sequential Google domain research across every still-missing report section.

Google results and fetched page text are retained as provenance-bearing discovery
evidence only. This module never writes scorecards, player figures, roles, squads,
or official XIs into report fields. Existing verified provider data is preserved.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOMAIN_FILE = ROOT / "data" / "google_research_domains.json"
FIXTURE_PATH = Path(os.environ.get("CRICKET_FIXTURE_PATH", ROOT / "data" / "fixture.json"))
RESEARCH_PATH = Path(os.environ.get("CRICKET_RESEARCH_PATH", ROOT / "data" / "research.json"))
CACHE_PATH = Path(os.environ.get("CRICKET_GOOGLE_DOMAIN_CACHE_PATH", ROOT / "data" / "google-domain-cache.json"))
MAX_DOMAINS = 50
MAX_RESULTS_PER_QUERY = 2
MAX_PAGE_CHARS = 12000
DEFAULT_BUDGET_SECONDS = 540


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        try:
            if os.path.exists(temporary):
                os.unlink(temporary)
        except OSError:
            pass


def load_domains(path: Path = DOMAIN_FILE):
    payload = json.loads(path.read_text(encoding="utf-8"))
    domains = payload.get("domains") if isinstance(payload, dict) else None
    if (payload.get("domain_count") != MAX_DOMAINS or not isinstance(domains, list)
            or len(domains) != MAX_DOMAINS):
        raise ValueError("Google research domain whitelist must contain exactly 50 domains")
    normalized = [str(item).strip().casefold().rstrip(".") for item in domains]
    if any(not re.fullmatch(r"[a-z0-9.-]+", item) for item in normalized) or len(set(normalized)) != MAX_DOMAINS:
        raise ValueError("Google research domain whitelist contains invalid or duplicate domains")
    return normalized


def _rows(value):
    return value if isinstance(value, list) else []


def _sourced_rows(rows, count, fields):
    if len(_rows(rows)) < count:
        return False
    for row in _rows(rows)[:count]:
        if not isinstance(row, dict) or any(not row.get(field) for field in fields):
            return False
        source = str(row.get("source_url") or row.get("source") or "")
        if not source.startswith("https://") or not str(row.get("match_id") or "").strip():
            return False
    return True


def missing_sections(research: dict) -> list[str]:
    """Return report sections whose structured, sourced evidence is insufficient."""
    target = research.get("target_match") or {}
    teams = _rows(research.get("teams"))[:2]
    missing = []
    if not target.get("team_1") or not target.get("team_2") or not target.get("date"):
        missing.append("fixture")
    squad = research.get("squad_source") or {}
    if squad.get("status") != "published_match_squads" or len(teams) != 2 or any(
        len(_rows(team.get("players"))) < 11 for team in teams
    ):
        missing.append("published_squads")
    xi = research.get("official_playing_xi") or {}
    if xi.get("status") not in {"confirmed", "verified"}:
        missing.append("official_xi")
    if not _sourced_rows(research.get("h2h_last_5"), 5, ("date", "teams", "score", "result")):
        missing.append("h2h_last_5")
    if not _sourced_rows(research.get("venue_last_10_matches"), 10,
                         ("date", "teams", "score", "result", "venue", "format", "gender")):
        missing.append("venue_last_10")
    ground = research.get("ground_stats") or {}
    metric_keys = ("average_first_innings", "average_second_innings", "highest_innings",
                   "lowest_completed_innings", "highest_successful_chase", "lowest_successful_defence")
    if any(not isinstance(ground.get(key), (int, float)) or isinstance(ground.get(key), bool)
           for key in metric_keys):
        missing.append("ground_stats")
    form = research.get("team_last_5") or {}
    same = (research.get("same_ground_last_5") or {}).get("by_team") or {}
    for team in teams:
        name = str(team.get("name") or "").strip()
        if not _sourced_rows(form.get(name), 5, ("date", "teams", "score", "result")) and "team_last_5" not in missing:
            missing.append("team_last_5")
        if not _sourced_rows(same.get(name), 5, ("date", "teams", "score", "result", "venue")) and "same_ground_last_5" not in missing:
            missing.append("same_ground_last_5")
    try:
        from scripts.validate_research_ready import validate_player_history_coverage
    except ImportError:
        validate_player_history_coverage = None
    for team in teams:
        for player in _rows(team.get("players")):
            records = _rows(player.get("recent_matches"))
            if validate_player_history_coverage:
                history_ok = validate_player_history_coverage(player)[0]
            else:
                history_ok = len(records) == 10 and player.get("history_status") == "complete_last_10"
            if not history_ok and "player_histories" not in missing:
                missing.append("player_histories")
    if not teams and "player_histories" not in missing:
        missing.append("player_histories")
    return missing


def build_query_plan(research: dict) -> dict[str, list[str]]:
    target = research.get("target_match") or {}
    a, b = str(target.get("team_1") or ""), str(target.get("team_2") or "")
    venue, day = str(target.get("venue") or ""), str(target.get("date") or "")
    year = day[:4]
    plan = {
        "fixture": [f'"{a}" "{b}" cricket fixture "{day}" "{venue}"'],
        "published_squads": [f'"{a}" "{b}" published squad "{day}" cricket',
                             f'"{a}" "{b}" squad list "{day}" cricket'],
        "official_xi": [f'"{a}" "{b}" official playing XI "{day}" toss'],
        "h2h_last_5": [f'"{a}" "{b}" T20 head to head last five scorecards'],
        "venue_last_10": [f'"{venue}" T20 last ten matches scorecards before "{day}"'],
        "ground_stats": [f'"{venue}" T20 ground average first innings second innings highest lowest score'],
        "team_last_5": [f'"{a}" "{b}" T20 last five match results scorecards {year}'],
        "same_ground_last_5": [f'"{a}" "{b}" "{venue}" T20 scorecards last five'],
        "player_histories": [],
    }
    player_terms = []
    for team in _rows(research.get("teams"))[:2]:
        team_name = str(team.get("name") or "")
        for player in _rows(team.get("players")):
            name = str(player.get("name") or "").strip()
            if name:
                player_terms.append(f'"{name}" "{team_name}"')
    # Batch every published-squad player into bounded Google queries. No player
    # is silently dropped by a fixed slice, even for squads larger than 11.
    for start in range(0, len(player_terms), 4):
        batch = " OR ".join(player_terms[start:start + 4])
        plan["player_histories"].append(f'({batch}) T20 scorecards batting bowling career')
    return plan


class SearchResults(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.casefold() != "a":
            return
        href = dict(attrs).get("href", "")
        if href.startswith("/url?"):
            href = urllib.parse.urljoin("https://www.google.com", href)
        parsed = urllib.parse.urlsplit(href)
        if parsed.hostname and parsed.hostname.casefold() in {"google.com", "www.google.com"} and parsed.path == "/url":
            params = urllib.parse.parse_qs(parsed.query)
            href = (params.get("q") or params.get("url") or [""])[0]
        parsed = urllib.parse.urlsplit(href)
        host = (parsed.hostname or "").casefold().rstrip(".")
        if parsed.scheme == "https" and host and host not in {"google.com", "www.google.com"}:
            self.links.append(href)


class PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        tag = tag.casefold()
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip += 1
        elif tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        tag = tag.casefold()
        if tag in {"script", "style", "noscript", "svg"} and self.skip:
            self.skip -= 1
        elif tag == "title":
            self.in_title = False

    def handle_data(self, data):
        value = " ".join(data.split())
        if not value:
            return
        if self.in_title:
            self.title = (self.title + " " + value).strip()
        if not self.skip:
            self.parts.append(value)


def google_search(query: str, timeout=12):
    api_key = os.environ.get("GOOGLE_CSE_API_KEY", "").strip()
    cx = os.environ.get("GOOGLE_CSE_CX", "").strip()
    if bool(api_key) != bool(cx):
        raise RuntimeError("Both Google CSE credentials must be configured together")
    if api_key and cx:
        url = "https://www.googleapis.com/customsearch/v1?" + urllib.parse.urlencode(
            {"key": api_key, "cx": cx, "q": query, "num": MAX_RESULTS_PER_QUERY})
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
        return [str(item.get("link") or "") for item in payload.get("items", [])
                if str(item.get("link") or "").startswith("https://")]
    url = "https://www.google.com/search?" + urllib.parse.urlencode({"q": query, "num": str(MAX_RESULTS_PER_QUERY), "gbv": "1"})
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
        "Accept": "text/html", "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", "replace")
    low = body.casefold()
    if any(term in low for term in ("unusual traffic", "recaptcha", "g-recaptcha", "before you continue", "automated queries")):
        raise RuntimeError("Google returned an anti-bot or consent challenge")
    parser = SearchResults()
    parser.feed(body)
    return parser.links


def _matches_domain(url: str, domain: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").casefold().rstrip(".")
        return (parsed.scheme.casefold() == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443)
                and (host == domain or host.endswith("." + domain)))
    except ValueError:
        return False


class _SameDomainRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, domain):
        super().__init__()
        self.domain = domain

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _matches_domain(newurl, self.domain):
            raise urllib.error.HTTPError(newurl, code, "Redirect outside approved domain blocked", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_page(url: str, domain: str, timeout=6) -> dict:
    if not _matches_domain(url, domain):
        raise ValueError("Search result host does not match the current whitelist domain")
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CricketResearch/1.0)",
        "Accept": "text/html,application/xhtml+xml"})
    opener = urllib.request.build_opener(_SameDomainRedirect(domain))
    with opener.open(request, timeout=timeout) as response:
        final_url = response.geturl()
        if not _matches_domain(final_url, domain):
            raise ValueError("Page redirected outside the current whitelist domain")
        raw = response.read(1_000_000).decode("utf-8", "replace")
    parser = PageText()
    parser.feed(raw)
    text = " ".join(parser.parts)
    return {"url": final_url, "title": parser.title[:300], "text": text[:MAX_PAGE_CHARS],
            "content_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "truncated": len(text) > MAX_PAGE_CHARS}


def evidence_conflicts(evidence):
    """Report same-section/same-URL content disagreements without choosing a winner."""
    versions = {}
    for row in evidence:
        if not isinstance(row, dict) or not row.get("content_sha256"):
            continue
        key = (str(row.get("section") or ""), str(row.get("url") or ""))
        versions.setdefault(key, {}).setdefault(str(row["content_sha256"]), []).append(
            str(row.get("domain") or "")
        )
    conflicts = []
    for (section, url), hashes in versions.items():
        if len(hashes) > 1:
            conflicts.append({
                "section": section, "url": url,
                "content_versions": [
                    {"content_sha256": digest, "domains": sorted(set(domains))}
                    for digest, domains in sorted(hashes.items())
                ],
                "resolution": "unresolved_no_evidence_promoted",
            })
    return conflicts


def _load_cache(path: Path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {"queries": {}, "pages": {}}
    except (OSError, json.JSONDecodeError):
        return {"queries": {}, "pages": {}}


def run_sequential_domain_research(*, research: dict, searcher=google_search, page_fetcher=fetch_page,
                                   domain_path: Path = DOMAIN_FILE, research_path: Path = RESEARCH_PATH,
                                   cache_path: Path = CACHE_PATH, max_domains=MAX_DOMAINS,
                                   budget_seconds=DEFAULT_BUDGET_SECONDS, clock=time.monotonic):
    domains = load_domains(domain_path)[:max(0, min(MAX_DOMAINS, int(max_domains)))]
    cache = _load_cache(cache_path)
    cache.setdefault("queries", {})
    cache.setdefault("pages", {})
    plan = build_query_plan(research)
    evidence = list(((research.get("google_domain_research") or {}).get("evidence") or []))
    seen = {(row.get("domain"), row.get("section"), row.get("url"), row.get("content_sha256"))
            for row in evidence if isinstance(row, dict)}
    register = research.get("google_missing_data_register") or {}
    domains_checked = []
    research["google_domain_research"] = {
        "policy": "google_search_sequential_50_domain_discovery_only",
        "max_domains": MAX_DOMAINS, "domains_checked": [],
        "evidence": evidence, "incomplete_sections": missing_sections(research),
        "conflicts": evidence_conflicts(evidence),
        "report_data_promoted": False, "checked_at": now_iso(),
    }
    started = clock()
    for ordinal, domain in enumerate(domains, 1):
        if clock() - started >= budget_seconds:
            break
        gaps = missing_sections(research)
        if not gaps:
            break
        useful = 0
        errors = []
        for section, queries in plan.items():
            still_missing = missing_sections(research)
            if section not in still_missing:
                continue
            # Player names are batched into a small number of queries per domain;
            # the page evidence remains individually linked to its section.
            # Search every player batch; do not silently truncate published-squad coverage.
            for query_text in queries:
                if clock() - started >= budget_seconds:
                    break
                query = f"site:{domain} {query_text}"
                query_key = hashlib.sha256(query.encode("utf-8")).hexdigest()
                if query_key in cache["queries"]:
                    urls = cache["queries"][query_key]
                else:
                    try:
                        urls = list(dict.fromkeys(searcher(query) or []))[:MAX_RESULTS_PER_QUERY]
                        # Cache successful responses only; transient failures must be retried.
                        cache["queries"][query_key] = urls
                    except Exception as exc:
                        urls = []
                        errors.append(str(exc)[:240])
                page_count = 0
                for url in urls:
                    if clock() - started >= budget_seconds or page_count >= MAX_RESULTS_PER_QUERY:
                        break
                    if not _matches_domain(url, domain):
                        continue
                    page_key = hashlib.sha256(url.encode("utf-8")).hexdigest()
                    if page_key in cache["pages"]:
                        page = cache["pages"][page_key]
                    else:
                        try:
                            page = page_fetcher(url, domain)
                            page["retrieved_at"] = now_iso()
                        except Exception as exc:
                            page = {"url": url, "status": "fetch_error", "error": str(exc)[:240],
                                    "retrieved_at": now_iso()}
                        # A failed fetch is transient evidence, not a cache hit.
                        if page.get("status") != "fetch_error":
                            cache["pages"][page_key] = page
                    identity = (domain, section, str(page.get("url") or url), page.get("content_sha256"))
                    if identity not in seen:
                        seen.add(identity)
                        evidence.append({
                            "domain": domain, "domain_ordinal": ordinal, "section": section,
                            "query": query, "url": str(page.get("url") or url),
                            "title": str(page.get("title") or ""),
                            "page_text": str(page.get("text") or ""),
                            "content_sha256": page.get("content_sha256"),
                            "evidence_status": "discovery_only_unverified",
                            "search_engine": "Google Search",
                            "retrieved_at": page.get("retrieved_at") or now_iso(),
                            "fetch_error": page.get("error"),
                        })
                        if page.get("text"):
                            useful += 1
                    page_count += 1
                register.setdefault(section, {})[domain] = {
                    "status": "page_content_found" if page_count else ("search_or_fetch_error" if errors else "no_useful_results"),
                    "pages_considered": page_count, "errors": errors[-3:], "checked_at": now_iso()
                }
                research["google_missing_data_register"] = register
                research["google_domain_research"] = {
                    "policy": "google_search_sequential_50_domain_discovery_only",
                    "max_domains": MAX_DOMAINS, "domains_checked": domains_checked + [
                        {"domain": domain, "ordinal": ordinal, "status": "in_progress"}],
                    "evidence": evidence, "incomplete_sections": missing_sections(research),
                    "conflicts": evidence_conflicts(evidence),
                    "report_data_promoted": False, "checked_at": now_iso(),
                }
                atomic_json(research_path, research)
                atomic_json(cache_path, cache)
        domains_checked.append({"domain": domain, "ordinal": ordinal,
                                "status": "page_content_found" if useful else ("errors" if errors else "no_useful_results"),
                                "useful_pages": useful})
        research["google_domain_research"]["domains_checked"] = domains_checked
        research["google_domain_research"]["incomplete_sections"] = missing_sections(research)
        atomic_json(research_path, research)
        atomic_json(cache_path, cache)
    result = {"domains_checked": domains_checked, "incomplete_sections": missing_sections(research),
              "required_sections_complete": not missing_sections(research),
              "report_data_promoted": False}
    research["google_domain_research"] = {
        "policy": "google_search_sequential_50_domain_discovery_only",
        "max_domains": MAX_DOMAINS, "domains_checked": domains_checked,
        "evidence": evidence, "incomplete_sections": result["incomplete_sections"],
        "required_sections_complete": result["required_sections_complete"],
        "conflicts": evidence_conflicts(evidence),
        "report_data_promoted": False, "checked_at": now_iso(),
    }
    research["google_missing_data_register"] = register
    atomic_json(research_path, research)
    atomic_json(cache_path, cache)
    return result


def main():
    if not FIXTURE_PATH.exists() or not RESEARCH_PATH.exists():
        raise SystemExit("Fixture or research state is missing; domain research was not started.")
    research = json.loads(RESEARCH_PATH.read_text(encoding="utf-8"))
    result = run_sequential_domain_research(research=research)
    print("Google domain research checked " + str(len(result["domains_checked"])) + " domains.")
    print("Remaining incomplete sections: " + (", ".join(result["incomplete_sections"]) or "none"))
    print("Discovery evidence was stored separately; no unverified data was promoted into report fields.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
