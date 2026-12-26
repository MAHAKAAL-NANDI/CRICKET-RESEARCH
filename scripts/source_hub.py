#!/usr/bin/env python3
"""Central, provenance-preserving index for every cricket research source.

Collectors keep their existing section-shaped output for compatibility. This hub
indexes those records once, deduplicates cross-provider copies, and exposes one
query interface so any report section can reuse records from any source.
"""
import hashlib
import json
import re
from datetime import date
from urllib.parse import urlsplit
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
HUB_OUTPUT = ROOT / "output" / "source_hub.json"
HUB_VERSION = 1

# This is a source catalogue, not a claim that every provider is already fetched.
# "active" means a collector already exists in this repository; "candidate" means
# a documented source to add through a dedicated adapter after access is tested.
SOURCE_REGISTRY = {
    # Existing repository collectors
    "cricsheet": {"url": "https://cricsheet.org/", "record_types": ["match", "player_appearance"], "integration": "active"},
    "espncricinfo": {"url": "https://www.espncricinfo.com/", "record_types": ["match", "player_appearance", "player_profile"], "integration": "active"},
    "cricbuzz": {"url": "https://www.cricbuzz.com/", "record_types": ["match", "player_appearance", "squad", "playing_xi"], "integration": "active"},
    "cricket_australia": {"url": "https://www.cricket.com.au/", "record_types": ["match", "player_appearance", "squad", "playing_xi"], "integration": "active"},
    "bbl": {"url": "https://www.cricket.com.au/matches/series/CA%3A4691/kfc-big-bash-league-2026-27", "record_types": ["fixture"], "integration": "candidate", "tier": "first_party_league", "limitations": "Official league adapter discovers fixtures only; no verified scorecard, XI or player-history collector."},
    "bpl": {"url": "https://www.bplt20.com.bd/", "record_types": ["fixture"], "integration": "candidate", "tier": "first_party_league", "limitations": "Official league adapter discovers fixtures only; no verified scorecard, XI or player-history collector."},
    "sa20": {"url": "https://www.sa20.co.za/", "record_types": ["fixture"], "integration": "candidate", "tier": "first_party_league", "limitations": "Official league adapter discovers fixtures only; no verified scorecard, XI or player-history collector."},
    "bigballsdata": {"url": "https://bigballsdata.com/", "record_types": ["match", "player_appearance"], "integration": "active"},
    "fenstats": {"url": "https://fenstats.in/", "record_types": ["match", "venue_stats"], "integration": "active"},
    "tigzig": {"url": "https://tigzig.com/", "record_types": ["player_appearance"], "integration": "excluded", "limitations": "Repository collector is Women's ODI-only and is outside the men's T20 research workflow."},
    "pavilion_t20_max": {"url": "https://pavilion-cricket.com/tdcc/archive", "record_types": ["match", "player_appearance"], "integration": "active"},
    "official_league_sources": {"url": "https://www.cricket.com.au/", "record_types": ["fixture"], "integration": "active_fixture_discovery", "limitations": "Discovers official league fixtures only; does not establish completed scorecards, squads, playing XIs, player histories or venue statistics."},
    "google_discovered": {"url": "https://www.google.com/", "record_types": ["match"], "integration": "active_discovery_only"},
    # First-party governing bodies and national boards: strongest for squads/XI,
    # team announcements, fixtures and official match reports.
    "icc": {"url": "https://www.icc-cricket.com/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "bcci": {"url": "https://www.bcci.tv/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "ecb": {"url": "https://www.ecb.co.uk/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "pcb": {"url": "https://www.pcb.com.pk/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "csa": {"url": "https://cricket.co.za/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "nzc": {"url": "https://www.nzc.nz/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "cwi": {"url": "https://www.windiescricket.com/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "bcb": {"url": "https://www.tigercricket.com.bd/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "slc": {"url": "https://srilankacricket.lk/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "acb": {"url": "https://cricket.af/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "cricket_ireland": {"url": "https://www.cricketireland.ie/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "kncb": {"url": "https://www.kncb.nl/en/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "cricket_hong_kong": {"url": "https://www.hkcricket.org/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "cricket_nepal": {"url": "https://cricketnepal.org.np/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "cricket_malaysia": {"url": "https://www.cricketmalaysia.com/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "cricket_namibia": {"url": "https://www.cricketnamibia.com/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "cricket_scotland": {"url": "https://www.cricketscotland.com/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "emirates_cricket": {"url": "https://www.emiratescricket.com/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "usa_cricket": {"url": "https://usacricket.org/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    "uganda_cricket": {"url": "https://www.ugandacricket.com/", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "first_party"},
    # Free/open web statistics, news and broadcaster/channel sources (candidate adapters).
    "cricmetric": {"url": "https://www.cricmetric.com/", "record_types": ["player_profile", "player_appearance", "venue_stats"], "integration": "candidate", "tier": "public_statistics"},
    "cricket_com": {"url": "https://www.cricket.com/", "record_types": ["match", "player_profile", "player_appearance", "squad", "playing_xi"], "integration": "candidate", "tier": "public_statistics"},
    "wisden": {"url": "https://www.wisden.com/", "record_types": ["match", "player_profile", "squad"], "integration": "candidate", "tier": "cricket_media"},
    "bbc_sport_cricket": {"url": "https://www.bbc.com/sport/cricket", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "cricket_media"},
    "sky_sports_cricket": {"url": "https://www.skysports.com/cricket", "record_types": ["match", "squad", "playing_xi"], "integration": "candidate", "tier": "cricket_broadcaster"},
    "icc_tv": {"url": "https://www.icc.tv/", "record_types": ["match", "video", "broadcast"], "integration": "candidate", "tier": "official_cricket_channel"},
    "cricket_channel": {"url": "https://www.youtube.com/@Cricket", "record_types": ["video", "broadcast", "match"], "integration": "candidate", "tier": "cricket_channel"},
    # Independent statistical archives and licensed data APIs.
    "howstat": {"url": "https://www.howstat.com/Cricket/", "record_types": ["match", "player_appearance", "player_profile", "venue_stats"], "integration": "candidate", "tier": "statistics_archive"},
    "opencricket": {"url": "https://opencricketapi.com/", "record_types": ["player_profile", "match"], "integration": "active_optional", "tier": "free_api", "monthly_limit": 1000},
    "cricket_database": {"url": "https://cricketdatabase.com/", "record_types": ["match", "player_profile", "venue_stats"], "integration": "candidate", "tier": "free_api", "daily_limit": 50, "full_scorecard_window_days": 30},
    "cricinnings": {"url": "https://cricinnings.in/", "record_types": ["match", "player_appearance", "player_profile", "venue_stats"], "integration": "candidate", "tier": "public_scorecard_provider", "limitations": "Public venue and scorecard pages are available; each record's format, gender, exact venue and coverage must be validated before use. No repository collector is active yet."},
    "cricstats": {"url": "https://github.com/patilamay/cricstats", "record_types": ["match", "player_appearance", "player_profile", "venue_stats"], "integration": "candidate", "tier": "public_dataset", "lineage": "cricsheet_plus_wikipedia"},
    "cricketwise": {"url": "https://cricketwise.org/data-sources/", "record_types": ["match", "player_appearance", "player_profile", "venue_stats"], "integration": "candidate", "tier": "public_dataset", "lineage": "cricsheet_derived"},
    "acs_online_records": {"url": "https://acscricket.com/?page_id=5580", "record_types": ["match", "player_appearance", "venue_stats"], "integration": "candidate", "tier": "free_public_records"},
    "cricketarchive": {"url": "https://cricketarchive.com/", "record_types": ["match", "player_appearance", "player_profile", "venue_stats"], "integration": "candidate", "tier": "licensed_archive"},
    "sportradar": {"url": "https://developer.sportradar.com/cricket/reference/cricket-overview", "record_types": ["match", "player_appearance", "player_profile", "venue_stats"], "integration": "candidate", "tier": "paid_api"},
    "roanuz": {"url": "https://www.cricketapi.com/v5/graphql/docs", "record_types": ["match", "player_appearance", "player_profile", "squad", "playing_xi"], "integration": "candidate", "tier": "paid_api"},
    "api_sports": {"url": "https://www.api-sports.io/documentation/cricket/v1", "record_types": ["match", "player_appearance", "player_profile"], "integration": "candidate", "tier": "paid_api"},
}

# One execution registry for providers that have working collectors in this repo.
# Each adapter writes evidence into data/research.json; the hub normalizes it afterward.
# Missing/failed providers are non-fatal: other adapters continue and readiness gates
# decide whether the combined evidence is sufficient for a report.
SOURCE_ADAPTERS = (
    {"provider": "cricsheet", "command": "fetch_cricsheet_histories.py", "timeout": 240, "env": {"FORCE_HISTORY_REFRESH": "1"}},
    {"provider": "cricbuzz", "command": "fetch_cricbuzz_player_histories.py", "timeout": 120},
    {"provider": "espncricinfo", "command": "fetch_espn_player_histories.py", "timeout": 240},
    {"provider": "espncricinfo", "command": "fetch_espncricinfo_statsguru_direct.py", "timeout": 480},
    {"provider": "opencricket", "command": "fetch_opencricket_profiles.py", "timeout": 360, "env": {"OPENCRICKET_MAX_PLAYERS": "5"}},
    {"provider": "cricsheet", "command": "fetch_team_last_5_cricsheet.py", "timeout": 180},
    {"provider": "cricsheet", "command": "fetch_h2h_cricsheet.py", "timeout": 300},
    {"provider": "opencricket", "command": "fetch_opencricket_research.py", "timeout": 360, "env": {"OPENCRICKET_MAX_DETAILS": "20"}},
    {"provider": "cricket_australia", "command": "fetch_cricket_australia_histories.py", "timeout": 120},
    {"provider": "pcb", "command": "fetch_pcb_top_end_histories.py", "timeout": 300},
    {"provider": "pavilion_t20_max", "command": "fetch_pavilion_t20_max_histories.py", "timeout": 480},
    {"provider": "bigballsdata", "command": "fetch_bigballsdata_histories.py", "timeout": 480, "env": {"BIGBALLSDATA_MAX_MATCHES": "120", "FORCE_HISTORY_REFRESH": "true"}},
    {"provider": "fenstats", "command": "fetch_fenstats_venue.py", "timeout": 180},
    {"provider": "google_discovered", "command": "fetch_google_discovered_venue.py", "timeout": 180},
    {"provider": "official_league_sources", "command": "fetch_official_league_sources.py", "timeout": 180},
)

def _norm(value):
    return " ".join(str(value or "").casefold().split())

def _json_key(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

def _record_id(record_type, key):
    raw = (record_type + "|" + _json_key(key)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]

def _source_url(record):
    return str(record.get("source_url") or record.get("source") or "").strip()


def _source_entries(record):
    """Preserve every provider URL collected for a record, not only its primary URL."""
    entries = []
    raw_sources = record.get("sources") or []
    if isinstance(raw_sources, (str, dict)):
        raw_sources = [raw_sources]
    for source in raw_sources:
        if isinstance(source, dict):
            url = str(source.get("url") or source.get("source_url") or "").strip()
            provider = str(source.get("provider") or "").strip()
        else:
            url = str(source or "").strip()
            provider = ""
        if url:
            entries.append({"provider": provider or _infer_provider(url), "url": url})
    primary = _source_url(record)
    if primary:
        entry = {"provider": _infer_provider(primary), "url": primary}
        if entry not in entries:
            entries.append(entry)
    return entries


def _infer_provider(url):
    try:
        host = (urlsplit(str(url)).hostname or "").casefold().rstrip(".")
    except ValueError:
        return "other"
    mapping = (
        ("cricsheet.org", "cricsheet"), ("espncricinfo.com", "espncricinfo"),
        ("cricbuzz.com", "cricbuzz"), ("cricket.com.au", "cricket_australia"), ("bigbash.com.au", "bbl"), ("bplt20.com.bd", "bpl"), ("sa20.co.za", "sa20"),
        ("bigballsdata.com", "bigballsdata"), ("fenstats.in", "fenstats"),
        ("tigzig.com", "tigzig"), ("pavilion-cricket.com", "pavilion_t20_max"), ("google.com", "google_discovered"),
        ("icc-cricket.com", "icc"), ("bcci.tv", "bcci"), ("ecb.co.uk", "ecb"),
        ("pcb.com.pk", "pcb"), ("cricket.co.za", "csa"), ("nzc.nz", "nzc"),
        ("windiescricket.com", "cwi"), ("tigercricket.com.bd", "bcb"),
        ("srilankacricket.lk", "slc"), ("cricket.af", "acb"),
        ("cricketireland.ie", "cricket_ireland"), ("kncb.nl", "kncb"), ("hkcricket.org", "cricket_hong_kong"), ("cricketnepal.org.np", "cricket_nepal"), ("cricketmalaysia.com", "cricket_malaysia"), ("cricketnamibia.com", "cricket_namibia"), ("cricketscotland.com", "cricket_scotland"), ("emiratescricket.com", "emirates_cricket"), ("usacricket.org", "usa_cricket"), ("ugandacricket.com", "uganda_cricket"), ("opencricketapi.com", "opencricket"), ("acscricket.com", "acs_online_records"), ("stats.acscricket.com", "acs_online_records"), ("howstat.com", "howstat"),
        ("cricmetric.com", "cricmetric"), ("cricinnings.in", "cricinnings"), ("cricket.com", "cricket_com"), ("wisden.com", "wisden"), ("bbc.com", "bbc_sport_cricket"), ("skysports.com", "sky_sports_cricket"), ("icc.tv", "icc_tv"),
        ("cricketarchive.com", "cricketarchive"), ("cricketdatabase.com", "cricket_database"), ("cricketwise.org", "cricketwise"), ("sportradar.com", "sportradar"),
        ("cricketapi.com", "roanuz"), ("api-sports.io", "api_sports"),
    )
    path = (urlsplit(str(url)).path or "").casefold()
    if host == "github.com" and path.startswith("/patilamay/cricstats"):
        return "cricstats"
    if host in ("youtube.com", "www.youtube.com") and path.startswith("/@cricket"):
        return "cricket_channel"
    return next((name for domain, name in mapping if host == domain or host.endswith("." + domain)), "other")

def _match_key(record):
    teams = sorted(_norm(x) for x in re.split(r"\s+vs\.?\s+", str(record.get("teams") or "")) if _norm(x))
    scores = []
    for part in re.split(r"\s+vs\.?\s+", str(record.get("score") or ""), flags=re.I):
        found = re.match(r"\s*(\d+)", part)
        if found:
            scores.append(found.group(1))
    date = str(record.get("date") or "")
    if date and len(teams) == 2 and len(scores) == 2:
        return ("scorecard", date, tuple(teams), tuple(sorted(scores)))
    match_id = str(record.get("match_id") or record.get("id") or "").strip()
    if match_id:
        return ("id", match_id)
    # Keep weakly identified records distinct rather than accidentally merging.
    return ("record", date, _norm(record.get("teams")), _norm(record.get("opponent")), _norm(record.get("venue")), _source_url(record))

def _merge_nonempty(target, incoming):
    for key, value in incoming.items():
        if value in (None, "", [], {}):
            continue
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge_nonempty(target[key], value)
        elif key not in target or target[key] in (None, "", [], {}):
            target[key] = value

def build_hub(data):
    """Build a shared searchable index without deleting existing section data."""
    records = {}
    section_index = defaultdict(list)

    def add(record_type, record, section, entity=None):
        if not isinstance(record, dict):
            return
        item = dict(record)
        sources = _source_entries(item)
        providers = sorted({source["provider"] for source in sources if source.get("provider")})
        has_https_source = any(str(source.get("url") or "").startswith("https://") for source in sources)
        if record_type == "team_form":
            key = ("team_form", str(item.get("date") or ""), _norm(item.get("team")), _norm(item.get("opponent")))
        elif record_type in ("match", "player_appearance"):
            key = _match_key(item)
            if record_type == "player_appearance":
                player_key = _norm(entity or item.get("player") or item.get("player_name"))
                date_key = str(item.get("date") or "")
                opponent_key = _norm(item.get("opponent"))
                if date_key and opponent_key:
                    key = ("appearance", date_key, opponent_key, player_key)
                else:
                    key = key + ("player", player_key)
        else:
            key = (record_type, _json_key(item))
        rid = _record_id(record_type, key)
        if rid not in records:
            records[rid] = {
                "record_id": rid,
                "record_type": record_type,
                "data": item,
                "sources": sources,
                "source_providers": providers,
                "sections": [section],
                "player": entity,
                "verification_status": str(item.get("verification_status") or ("source_present" if has_https_source else "unverified")),
            }
        else:
            current = records[rid]
            _merge_nonempty(current["data"], item)
            for source in sources:
                if source not in current["sources"]:
                    current["sources"].append(source)
            for provider in providers:
                if provider not in current["source_providers"]:
                    current["source_providers"].append(provider)
            if section not in current["sections"]:
                current["sections"].append(section)
        if rid not in section_index[section]:
            section_index[section].append(rid)

    for row in data.get("official_league_records") or []:
        add(str(row.get("record_type") or "match"), row, "official_league_sources", row.get("player"))

    for section in ("h2h_last_5", "venue_last_10_matches"):
        for row in data.get(section) or []:
            add("match", row, section)

    same = data.get("same_ground_last_5") or {}
    for row in same.get("matches") or []:
        add("match", row, "same_ground_last_5")
    # The current collector stores the correct per-team panel under by_team;
    # index those records independently of the all-teams venue-last-ten sample.
    for team, rows in (same.get("by_team") or {}).items():
        for row in rows or []:
            enriched = dict(row)
            enriched.setdefault("team", team)
            add("match", enriched, "same_ground_last_5")

    for team, rows in (data.get("team_last_5") or {}).items():
        for row in rows or []:
            enriched = dict(row)
            enriched.setdefault("team", team)
            # Convert the team-form orientation to the common scorecard shape so
            # this same match can be reused by H2H/venue/player research.
            if not enriched.get("teams") and enriched.get("opponent"):
                enriched["teams"] = str(team) + " vs " + str(enriched.get("opponent"))
            if enriched.get("opponent_score"):
                own_score = str(enriched.get("score") or "").strip()
                opponent_score = str(enriched.get("opponent_score") or "").strip()
                if own_score and opponent_score and " vs " not in own_score.casefold():
                    enriched["score"] = own_score + " vs " + opponent_score
            # Publish one canonical match record as well as the team-oriented
            # form view. This lets H2H, venue and same-ground sections reuse
            # the same scorecard regardless of which collector supplied it.
            if enriched.get("teams") and enriched.get("score"):
                add("match", enriched, "team_last_5")
            add("team_form", enriched, "team_last_5")

    for team in data.get("teams") or []:
        for player in team.get("players") or []:
            player_name = player.get("name")
            for row in player.get("recent_matches") or []:
                enriched = dict(row)
                enriched.setdefault("player", player_name)
                enriched.setdefault("team", team.get("name"))
                add("player_appearance", enriched, "player_histories", player_name)
            if player_name:
                add("player_profile", {
                    "name": player_name, "team": team.get("name"),
                    "role": player.get("role"), "role_verified": player.get("role_verified"),
                    "profile": player.get("profile"), "source": player.get("profile_source") or player.get("source"),
                    "opencricket_career": (player.get("opencricket_profile") or {}).get("career"),
                    "opencricket_matches": (player.get("opencricket_profile") or {}).get("matches"),
                    "opencricket_source": (player.get("opencricket_profile") or {}).get("source_url"),
                    "opencricket_sources": (player.get("opencricket_profile") or {}).get("sources") or [],
                    "history_status": player.get("history_status"),
                    "history_required_records": player.get("history_required_records"),
                    "history_career_coverage": player.get("history_career_coverage") or {},
                    "history_checked_at": player.get("history_checked_at"),
                    "history_sources_checked": player.get("history_sources_checked") or [],
                    "source_url": (player.get("opencricket_profile") or {}).get("source_url"),
                    "sources": (player.get("opencricket_profile") or {}).get("sources") or [],
                }, "player_profiles", player_name)

    published = data.get("published_squads") or {}
    for team_name, names in (published.get("teams") or {}).items():
        team_source = (published.get("sources") or {}).get(team_name) or published.get("source") or (data.get("squad_source") or {}).get("source")
        source_rows = [{"provider": "official_board", "url": team_source}] if team_source else []
        add("squad", {"team": team_name, "players": names,
                      "source": team_source, "sources": source_rows,
                      "fixture_key": published.get("fixture_key")}, "squads")
    xi = data.get("official_playing_xi") or {}
    for team_name, names in (xi.get("teams") or {}).items():
        add("playing_xi", {"team": team_name, "players": names, "status": xi.get("status"),
                           "source": xi.get("source"), "announced_at": xi.get("announced_at"),
                           "target_match_key": xi.get("target_match_key")}, "official_playing_xi")

    stats = data.get("ground_stats")
    if isinstance(stats, dict) and stats:
        add("venue_stats", stats, "ground_stats")

    # Stable ordering makes diffs reproducible and makes the hub safe to cache.
    ordered = sorted(records.values(), key=lambda x: (x["record_type"], x["record_id"]))
    return {
        "version": HUB_VERSION,
        "target_match": data.get("target_match") or {},
        "source_registry": SOURCE_REGISTRY,
        "records": ordered,
        "section_index": dict(section_index),
        "record_count": len(ordered),
        "provider_count": len({p for row in ordered for p in row["source_providers"]}),
    }

def is_completed_match_before_target(record, target_date):
    """Exclude scheduled/undated rows; accept only dated scorecards with a result before fixture day."""
    try:
        record_day = date.fromisoformat(str(record.get("date") or "")[:10])
        target_day = date.fromisoformat(str(target_date or "")[:10])
    except (ValueError, TypeError):
        return False
    if record_day >= target_day:
        return False
    teams = str(record.get("teams") or "").lower().split(" vs ")
    scores = str(record.get("score") or "").lower().split(" vs ")
    if len(teams) != 2 or not all(team.strip() for team in teams):
        return False
    if len(scores) != 2 or not all(part.lstrip()[:1].isdigit() for part in scores):
        return False
    result = " ".join(str(record.get("result") or "").casefold().split())
    if not result or result in {"scheduled", "upcoming", "fixture", "not started", "yet to begin", "live", "in progress"}:
        return False
    return True


def is_completed_team_form_before_target(record, target_date):
    """Team-form gate: prior date, opponent, separate scores and completed result."""
    try:
        record_day = date.fromisoformat(str(record.get("date") or "")[:10])
        target_day = date.fromisoformat(str(target_date or "")[:10])
    except (ValueError, TypeError):
        return False
    if record_day >= target_day or not str(record.get("opponent") or "").strip():
        return False
    own_score = str(record.get("score") or "").strip()
    opponent_score = str(record.get("opponent_score") or "").strip()
    if not own_score or not opponent_score:
        return False
    if not re.match(r"^\d", own_score) or not re.match(r"^\d", opponent_score):
        return False
    result = " ".join(str(record.get("result") or "").casefold().split())
    if not result or result in {"scheduled", "upcoming", "fixture", "not started", "yet to begin", "live", "in progress", "—", "-"}:
        return False
    return True


def query_hub(hub, record_types=None, sections=None, providers=None, player=None, venue=None, limit=None):
    """Return shared records; combine filters, allowing cross-section reuse."""
    types = set(record_types or [])
    section_set = set(sections or [])
    provider_set = set(providers or [])
    output = []
    for row in hub.get("records") or []:
        if types and row.get("record_type") not in types:
            continue
        if section_set and not section_set.intersection(row.get("sections") or []):
            continue
        if provider_set and not provider_set.intersection(row.get("source_providers") or []):
            continue
        if player and _norm(row.get("player") or row.get("data", {}).get("player") or row.get("data", {}).get("name")) != _norm(player):
            continue
        if venue and _norm(venue) not in _norm(row.get("data", {}).get("venue")):
            continue
        output.append(row)
    return output[:limit] if limit else output

def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    hub = build_hub(data)
    # Keep the shared index runner-local and transient. Do not duplicate match
    # payloads into the persistent research database or any archive.
    HUB_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    HUB_OUTPUT.write_text(json.dumps(hub, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Central source hub built for this run: {} records from {} providers.".format(hub["record_count"], hub["provider_count"]))

if __name__ == "__main__":
    main()
