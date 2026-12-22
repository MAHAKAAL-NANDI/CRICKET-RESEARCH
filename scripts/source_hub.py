#!/usr/bin/env python3
"""Central, provenance-preserving index for every cricket research source.

Collectors keep their existing section-shaped output for compatibility. This hub
indexes those records once, deduplicates cross-provider copies, and exposes one
query interface so any report section can reuse records from any source.
"""
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
HUB_OUTPUT = ROOT / "output" / "source_hub.json"
HUB_VERSION = 1

# Existing source adapters and future adapters register here. A provider is not
# restricted to one section: its records enter the same searchable collection.
SOURCE_REGISTRY = {
    "cricsheet": {"url": "https://cricsheet.org/", "record_types": ["match", "player_appearance"]},
    "espncricinfo": {"url": "https://www.espncricinfo.com/", "record_types": ["match", "player_appearance", "player_profile"]},
    "cricbuzz": {"url": "https://www.cricbuzz.com/", "record_types": ["match", "player_appearance", "squad", "playing_xi"]},
    "cricket_australia": {"url": "https://www.cricket.com.au/", "record_types": ["match", "player_appearance", "squad", "playing_xi"]},
    "bigballsdata": {"url": "https://bigballsdata.com/", "record_types": ["match", "player_appearance"]},
    "fenstats": {"url": "https://fenstats.in/", "record_types": ["match", "venue_stats"]},
    "tigzig": {"url": "https://tigzig.com/", "record_types": ["player_appearance"]},
    "google_discovered": {"url": "https://www.google.com/", "record_types": ["match"]},
    "official_board": {"url": "https://www.icc-cricket.com/", "record_types": ["squad", "playing_xi"]},
}

def _norm(value):
    return " ".join(str(value or "").casefold().split())

def _json_key(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

def _record_id(record_type, key):
    raw = (record_type + "|" + _json_key(key)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]

def _source_url(record):
    return str(record.get("source_url") or record.get("source") or "").strip()

def _infer_provider(url):
    host = re.sub(r"^https?://", "", url.casefold()).split("/")[0].split(":")[0]
    mapping = (
        ("cricsheet.org", "cricsheet"),
        ("espncricinfo.com", "espncricinfo"),
        ("cricbuzz.com", "cricbuzz"),
        ("cricket.com.au", "cricket_australia"),
        ("bigballsdata", "bigballsdata"),
        ("fenstats.in", "fenstats"),
        ("tigzig", "tigzig"),
        ("google.", "google_discovered"),
        ("icc-cricket.com", "official_board"),
    )
    return next((name for token, name in mapping if token in host), "other")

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
        url = _source_url(item)
        provider = _infer_provider(url)
        if url:
            sources = [{"provider": provider, "url": url}]
        else:
            sources = []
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
                "source_providers": [provider] if url else [],
                "sections": [section],
                "player": entity,
                "verification_status": str(item.get("verification_status") or ("source_present" if url.startswith("https://") else "unverified")),
            }
        else:
            current = records[rid]
            _merge_nonempty(current["data"], item)
            for source in sources:
                if source not in current["sources"]:
                    current["sources"].append(source)
            if provider not in current["source_providers"]:
                current["source_providers"].append(provider)
            if section not in current["sections"]:
                current["sections"].append(section)
        if rid not in section_index[section]:
            section_index[section].append(rid)

    for section in ("h2h_last_5", "venue_last_10_matches"):
        for row in data.get(section) or []:
            add("match", row, section)

    same = data.get("same_ground_last_5") or {}
    for row in same.get("matches") or []:
        add("match", row, "same_ground_last_5")

    for team, rows in (data.get("team_last_5") or {}).items():
        for row in rows or []:
            enriched = dict(row)
            enriched.setdefault("team", team)
            # Convert the team-form orientation to the common scorecard shape so
            # this same match can be reused by H2H/venue/player research.
            if not enriched.get("teams") and enriched.get("opponent"):
                enriched["teams"] = str(team) + " vs " + str(enriched.get("opponent"))
            if not enriched.get("score") and enriched.get("opponent_score"):
                enriched["score"] = str(enriched.get("score") or "") + " vs " + str(enriched.get("opponent_score"))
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
                }, "player_profiles", player_name)

    published = data.get("published_squads") or {}
    for team_name, names in (published.get("teams") or {}).items():
        add("squad", {"team": team_name, "players": names,
                      "source": published.get("source") or (data.get("squad_source") or {}).get("source"),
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
        if player and _norm(row.get("player") or row.get("data", {}).get("player")) != _norm(player):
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
