#!/usr/bin/env python3
"""Section-oriented status audit against the canonical, provenance-preserving Sources Hub.

All collectors run sequentially against data/research.json because legacy adapters
mutate that shared store. This audit is non-destructive: it writes only a
run-local section status artifact and never fabricates or weakens report gates.
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HUB_PATH = ROOT / "output" / "source_hub.json"
FIXTURE_PATH = ROOT / "data" / "fixture.json"
STATUS_PATH = ROOT / "output" / "section_research_status.json"

SECTION_CONTRACTS = (
    ("h2h_last_5", "Last 5 head-to-head", "match", 5, ("h2h_last_5",),
     ("date", "teams", "score", "result")),
    ("team_form_last_5", "Last 5 overall form per team", "team_form", 5, ("team_last_5",),
     ("date", "team", "opponent", "score", "opponent_score", "result")),
    ("venue_last_10", "Last 10 completed matches at target venue", "match", 10, ("venue_last_10_matches",),
     ("date", "teams", "score", "result", "venue")),
    ("player_histories", "Player batting and bowling histories", "player_appearance", 1, ("player_histories",),
     ("date", "opponent")),
    ("squads", "Full published squads with source", "squad", 2, ("squads",),
     ("team", "players")),
    ("official_playing_xi", "Exact-fixture verified official playing XI", "playing_xi", 2, ("official_playing_xi",),
     ("team", "players", "source", "target_match_key")),
)

def _norm(value):
    return " ".join(str(value or "").casefold().split())

def _source_urls(record):
    urls = []
    data = record.get("data") or {}
    for item in record.get("sources") or []:
        if isinstance(item, dict) and str(item.get("url") or "").startswith("https://"):
            urls.append(str(item["url"]))
    for key in ("source_url", "source"):
        value = data.get(key)
        if isinstance(value, str) and value.startswith("https://"):
            urls.append(value)
    return sorted(set(urls))

def section_status(hub, key, title, record_type, minimum, section_tags, fields,
                  target_date, target_venue, teams, target_match_key):
    candidates = []
    for record in hub.get("records") or []:
        if record.get("record_type") != record_type:
            continue
        # Hub section tags are useful retrieval hints, but cross-section reuse
        # is allowed when the underlying record itself matches the contract.
        data = record.get("data") or {}
        urls = _source_urls(record)
        if not urls:
            continue
        day = str(data.get("date") or "")
        if day and day >= target_date:
            continue
        if record_type in {"match", "team_form", "player_appearance"} and not day:
            continue
        if key == "h2h_last_5":
            sides = _norm(data.get("teams")).split(" vs ")
            if len(sides) != 2 or set(sides) != {_norm(teams[0]), _norm(teams[1])}:
                continue
        elif key == "team_form_last_5":
            if _norm(data.get("team")) not in {_norm(teams[0]), _norm(teams[1])}:
                continue
        elif key == "venue_last_10":
            if _norm(target_venue) not in _norm(data.get("venue")):
                continue
        elif key == "official_playing_xi":
            if data.get("target_match_key") != target_match_key:
                continue
        valid_fields = all(data.get(field) not in (None, "", [], {}) for field in fields)
        if not valid_fields:
            continue
        candidates.append((day, record.get("record_id"), data, urls))
    candidates.sort(key=lambda item: item[0], reverse=True)
    unique = {}
    for day, rid, data, urls in candidates:
        unique.setdefault(rid, (day, data, urls))
    found = len(unique)
    urls = sorted({url for _, _, srcs in unique.values() for url in srcs})
    return {"section": key, "title": title, "records_found": found,
            "minimum_records": minimum, "complete": found >= minimum,
            "source_urls": urls}

def build_status(hub, fixture):
    target = fixture.get("target_match") or hub.get("target_match") or {}
    teams = (str(target.get("team_1") or ""), str(target.get("team_2") or ""))
    target_date = str(target.get("date") or "")
    target_venue = str(target.get("venue") or "")
    match_key = "|".join((teams[0], teams[1], target_date))
    sections = [section_status(hub, *contract, target_date, target_venue, teams, match_key)
                for contract in SECTION_CONTRACTS]
    # Team form must independently cover both target teams, not merely five rows
    # pooled across the teams. Report readiness validator remains authoritative.
    form_rows = [row for row in hub.get("records") or []
                 if row.get("record_type") == "team_form"
                 and str((row.get("data") or {}).get("date") or "") < target_date
                 and _source_urls(row)]
    form_counts = {team: len({row.get("record_id") for row in form_rows
                              if _norm((row.get("data") or {}).get("team")) == _norm(team)})
                   for team in teams}
    form_section = next(item for item in sections if item["section"] == "team_form_last_5")
    form_section["records_by_team"] = form_counts
    form_section["complete"] = all(count >= 5 for count in form_counts.values())
    form_section["records_found"] = sum(form_counts.values())
    # Same-ground panel must include each team's own five venue matches.
    same_ground = []
    for team in teams:
        matches = set()
        for row in hub.get("records") or []:
            if row.get("record_type") != "match" or not _source_urls(row):
                continue
            data = row.get("data") or {}
            if str(data.get("date") or "") >= target_date:
                continue
            if _norm(target_venue) not in _norm(data.get("venue")):
                continue
            sides = _norm(data.get("teams")).split(" vs ")
            if len(sides) == 2 and _norm(team) in sides:
                # Deduplicate mirrored rows/sources for the same real fixture.\n                fingerprint = "|".join((_norm(data.get("date")), _norm(data.get("teams")), _norm(data.get("venue"))))\n                matches.add(fingerprint)
        same_ground.append(len(matches))
    sections.append({"section": "same_ground_each_team_last_5",
                     "title": "Each team's own last 5 at target venue",
                     "records_by_team": dict(zip(teams, same_ground)),
                     "minimum_records_per_team": 5,
                     "complete": all(count >= 5 for count in same_ground)})
    return {"target_match": target, "complete": all(item.get("complete") for item in sections),
            "sections": sections,
            "policy": "Status audit only; strict report readiness and XI provenance validators remain mandatory."}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hub", type=Path, default=HUB_PATH)
    parser.add_argument("--fixture", type=Path, default=FIXTURE_PATH)
    parser.add_argument("--output", type=Path, default=STATUS_PATH)
    args = parser.parse_args()
    hub = json.loads(args.hub.read_text(encoding="utf-8"))
    fixture = json.loads(args.fixture.read_text(encoding="utf-8"))
    status = build_status(hub, fixture)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(status, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    incomplete = [item["section"] for item in status["sections"] if not item.get("complete")]
    print("Section research audit: " + ("all sections meet audit contracts" if not incomplete
          else "incomplete: " + ", ".join(incomplete)))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
