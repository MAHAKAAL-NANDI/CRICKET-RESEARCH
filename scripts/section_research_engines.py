#!/usr/bin/env python3
"""Section-oriented research engine plan for the central cricket Sources Hub.

This module defines the independently auditable section contracts. Collectors
write to the canonical research store; the hub then normalizes and deduplicates
their evidence. Do not run collectors concurrently until each has an isolated
output file (the current collectors mutate data/research.json).
"""
from dataclasses import dataclass
from typing import Callable, Any

@dataclass(frozen=True)
class SectionEngine:
    key: str
    title: str
    required_record_type: str
    minimum_records: int
    section_tags: tuple[str, ...]
    primary_collectors: tuple[str, ...]
    fallback_collectors: tuple[str, ...]
    required_fields: tuple[str, ...]

# Source names correspond to the source registry / collector names. Each section
# can reuse records from the central hub, not only records tagged to its own
# collector. Provenance and fixture date/format/venue filters remain mandatory.
SECTION_ENGINES = (
    SectionEngine("h2h_last_5", "Last 5 head-to-head", "match", 5,
        ("h2h_last_5",), ("fetch_h2h_cricsheet.py",),
        ("fetch_opencricket_research.py", "fetch_google_discovered_venue.py"),
        ("date", "teams", "score", "result", "source_url")),
    SectionEngine("team_form_last_5", "Last 5 overall form per team", "team_form", 5,
        ("team_last_5",), ("fetch_team_last_5_cricsheet.py",),
        ("fetch_opencricket_research.py",),
        ("date", "team", "opponent", "score", "result", "source_url")),
    SectionEngine("venue_last_10", "Last 10 completed matches at target venue", "match", 10,
        ("venue_last_10",), ("fetch_fenstats_venue.py",),
        ("fetch_google_discovered_venue.py", "fetch_opencricket_research.py"),
        ("date", "teams", "score", "result", "venue", "source_url")),
    SectionEngine("same_ground_each_team_last_5", "Each team's own last 5 at target venue", "match", 5,
        ("same_ground_last_5",), ("fetch_cricsheet_histories.py",),
        ("fetch_fenstats_venue.py", "fetch_google_discovered_venue.py",
         "fetch_opencricket_research.py"),
        ("date", "teams", "score", "result", "venue", "source_url")),
    SectionEngine("player_histories", "Batting and bowling histories for listed players", "player_appearance", 10,
        ("player_histories",), ("fetch_cricsheet_histories.py",),
        ("fetch_cricbuzz_player_histories.py", "fetch_espn_player_histories.py",
         "fetch_opencricket_research.py", "fetch_cricket_australia_histories.py",
         "fetch_pcb_top_end_histories.py", "fetch_pavilion_t20_max_histories.py",
         "fetch_bigballsdata_histories.py"),
        ("date", "opponent", "format", "source_url")),
    SectionEngine("squads_and_xi", "Published squads then exact official XI", "squad", 11,
        ("squad", "playing_xi"), ("fetch_match_squads.py",),
        ("poll_cricbuzz_playing_xi.py", "verify_official_board_xi.py"),
        ("fixture_key", "source_url", "announcement_time")),
)

def section_evidence(hub: dict, engine: SectionEngine,
                    *, target_date: str, target_venue: str = "",
                    team_names: tuple[str, ...] = ()) -> list[dict]:
    """Select provenance-carrying hub rows, with target fixture scope filters.

    This is a retrieval primitive; exact domain validation (T20/gender, venue
    aliases, completed-result semantics, exact XI binding) is delegated to the
    authoritative report readiness validators.
    """
    rows = []
    records = hub.get("records", [])
    for record in records:
        if record.get("record_type") != engine.required_record_type:
            continue
        data = record.get("data") or {}
        date = str(data.get("date") or "")
        if not date or date >= target_date:
            continue
        source = str(data.get("source_url") or data.get("source") or "")
        if not source.startswith("https://"):
            continue
        if engine.key in {"venue_last_10", "same_ground_each_team_last_5"}:
            if not target_venue or target_venue.casefold() not in str(data.get("venue") or "").casefold():
                continue
        if engine.key == "same_ground_each_team_last_5":
            sides = str(data.get("teams") or "").casefold()
            if not any(team.casefold() in sides for team in team_names):
                continue
        if engine.key == "h2h_last_5":
            sides = str(data.get("teams") or "").casefold()
            if len(team_names) != 2 or not all(team.casefold() in sides for team in team_names):
                continue
        rows.append(data)
    rows.sort(key=lambda item: str(item.get("date") or ""), reverse=True)
    return rows

def section_status(hub: dict, engine: SectionEngine, **scope: Any) -> dict:
    evidence = section_evidence(hub, engine, **scope)
    valid = [row for row in evidence
             if all(row.get(field) not in (None, "") for field in engine.required_fields)]
    return {"section": engine.key, "title": engine.title,
            "records_found": len(valid), "minimum_records": engine.minimum_records,
            "complete": len(valid) >= engine.minimum_records,
            "source_urls": sorted({str(row.get("source_url") or row.get("source"))
                                   for row in valid})}

def research_status(hub: dict, **scope: Any) -> dict:
    sections = [section_status(hub, engine, **scope) for engine in SECTION_ENGINES]
    return {"complete": all(item["complete"] for item in sections),
            "sections": sections,
            "note": "Incomplete sections require alternate-source collection; never fabricate missing evidence."}
