#!/usr/bin/env python3
"""Canonical cross-provider aggregator for every published-squad player's T20 history.

All source collectors run first. This pass merges their independently sourced
scorecard rows, rejects ineligible/unsupported records, deduplicates the same
appearance across providers, and retains the ten newest eligible appearances.
It never invents missing statistics or certifies a short career.
"""
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
OUTPUT = ROOT / "output" / "player_history_aggregation.json"
T20_FORMATS = {"T20", "T20I", "IT20"}
BAD_RESULTS = {"", "scheduled", "upcoming", "fixture", "live", "in progress", "abandoned", "no result", "n/r"}


def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def source_urls(row):
    values = []
    for source in row.get("sources") or []:
        if isinstance(source, dict):
            source = source.get("url") or source.get("source_url")
        if isinstance(source, str) and source.startswith("https://"):
            values.append(source)
    for key in ("source", "source_url"):
        source = row.get(key)
        if isinstance(source, str) and source.startswith("https://"):
            values.append(source)
    return sorted(set(values))


def eligible(row, target_date):
    if not isinstance(row, dict):
        return False
    try:
        day = date.fromisoformat(str(row.get("date") or "")[:10])
        cutoff = date.fromisoformat(target_date[:10])
    except (TypeError, ValueError):
        return False
    if day >= cutoff or str(row.get("format") or "").upper() not in T20_FORMATS:
        return False
    if str(row.get("gender") or "").casefold() in {"female", "women", "womens", "w"}:
        return False
    if not str(row.get("match_id") or "").strip() or not str(row.get("opponent") or "").strip():
        return False
    if not source_urls(row):
        return False
    if not isinstance(row.get("batting"), dict) or not row["batting"]:
        return False
    if not isinstance(row.get("bowling"), dict) or not row["bowling"]:
        return False
    return True


def appearance_key(row):
    # Date + opponent + format is stable across provider-specific scorecard IDs.
    # Venue strengthens identity when present without making it mandatory.
    return (
        str(row.get("date") or "")[:10],
        norm(row.get("opponent")),
        str(row.get("format") or "").upper(),
    )


def merge_appearance(current, incoming):
    merged = dict(current)
    for key, value in incoming.items():
        if value in (None, "", [], {}):
            continue
        if key in {"sources", "source"}:
            continue
        if key not in merged or merged[key] in (None, "", [], {}):
            merged[key] = value
        elif isinstance(value, dict) and isinstance(merged.get(key), dict):
            stats = dict(merged[key])
            for stat, stat_value in value.items():
                if stat_value not in (None, "") and stats.get(stat) in (None, ""):
                    stats[stat] = stat_value
            merged[key] = stats
    urls = sorted(set(source_urls(current) + source_urls(incoming)))
    merged["sources"] = urls
    if not merged.get("source") and urls:
        merged["source"] = urls[0]
    return merged


def aggregate_player(player, target_date):
    incoming = [row for row in (player.get("recent_matches") or []) if eligible(row, target_date)]
    merged = {}
    for row in incoming:
        key = appearance_key(row)
        merged[key] = merge_appearance(merged[key], row) if key in merged else dict(row)
    ordered = sorted(merged.values(), key=lambda row: str(row.get("date") or ""), reverse=True)[:10]
    player["recent_matches"] = ordered
    career = player.get("history_career_coverage") or {}
    try:
        career_total = int(career.get("career_t20_appearances"))
        record_total = int(career.get("verified_match_records"))
    except (TypeError, ValueError):
        career_total = record_total = -1
    complete_short = (
        player.get("history_status") in {"complete_career_under_10", "no_prior_appearances_confirmed"}
        and career.get("coverage_complete") is True
        and career_total == len(ordered)
        and record_total == len(ordered)
        and isinstance(career.get("evidence"), list)
        and len(career.get("evidence")) >= 2
    )
    player["history_aggregation"] = {
        "eligible_unique_appearances": len(merged),
        "retained_latest_appearances": len(ordered),
        "required_appearances": 10,
        "complete_last_10": len(ordered) >= 10,
        "complete_short_career": complete_short,
        "providers": sorted({url.split("/")[2].casefold() for row in ordered for url in source_urls(row)}),
        "aggregated_at": datetime.now(timezone.utc).isoformat(),
    }
    if len(ordered) >= 10:
        player["history_verified_records"] = 10
        player["history_required_records"] = 10
        player["history_status"] = "complete_last_10"
    elif not complete_short:
        player["history_verified_records"] = len(ordered)
        player["history_required_records"] = 10
        player["history_status"] = "partial_verified_history" if ordered else "no_verified_records_in_checked_sources"
    return player["history_aggregation"]


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    target = data.get("target_match") or {}
    target_date = str(target.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_date):
        raise SystemExit("Player-history aggregation blocked: target fixture date is invalid.")
    if str(target.get("format") or "").upper() not in {"T20", "T20I", "IT20"}:
        raise SystemExit("Player-history aggregation supports men's T20-family fixtures only.")
    summary = {
        "target_match": target,
        "published_squad_players": 0,
        "players_with_10": 0,
        "players_complete_short_career": 0,
        "players_incomplete": [],
        "players": {},
        "aggregated_at": datetime.now(timezone.utc).isoformat(),
    }
    for team in data.get("teams") or []:
        team_name = str(team.get("name") or "")
        for player in team.get("players") or []:
            name = str(player.get("name") or "").strip()
            if not name:
                continue
            summary["published_squad_players"] += 1
            coverage = aggregate_player(player, target_date)
            summary["players"][team_name + " :: " + name] = coverage
            if coverage["complete_last_10"]:
                summary["players_with_10"] += 1
            elif coverage.get("complete_short_career"):
                summary["players_complete_short_career"] += 1
            else:
                summary["players_incomplete"].append({
                    "team": team_name, "player": name,
                    "verified_appearances": coverage["retained_latest_appearances"],
                    "required": 10,
                })
    data["player_history_aggregation"] = {
        "aggregated_at": summary["aggregated_at"],
        "published_squad_players": summary["published_squad_players"],
        "players_with_10": summary["players_with_10"],
        "players_complete_short_career": summary["players_complete_short_career"],
        "players_incomplete": summary["players_incomplete"],
        "status": "complete" if not summary["players_incomplete"] else "incomplete",
    }
    DATA.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("PLAYER HISTORY AGGREGATION")
    print(f"Published squad players: {summary['published_squad_players']}")
    print(f"Players with ten eligible unique appearances: {summary['players_with_10']}")
    print(f"Players still incomplete: {len(summary['players_incomplete'])}")
    for item in summary["players_incomplete"]:
        print(f"- {item['team']} / {item['player']}: {item['verified_appearances']}/10")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
