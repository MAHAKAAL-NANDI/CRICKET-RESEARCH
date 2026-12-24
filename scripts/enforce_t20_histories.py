#!/usr/bin/env python3
"""Normalize recent T20/T20I history without dropping women's records on women's fixtures."""
import json
import sys
from pathlib import Path

P = Path("data/research.json")


def target_gender(match):
    """Prefer explicit fixture gender; otherwise infer common women's-team labels."""
    explicit = str(match.get("gender") or "").strip().casefold()
    if explicit in {"female", "women", "woman"}:
        return "female"
    if explicit in {"male", "men", "man"}:
        return "male"
    labels = " ".join(str(match.get(k) or "") for k in ("team_1", "team_2", "competition")).casefold()
    if any(token in labels for token in ("women", "woman", "female")):
        return "female"
    # Abbreviated team naming convention, e.g. "India W" / "India Women".
    import re
    if any(re.search(r"(?:^|\\s)w(?:$|\\s)", str(match.get(k) or ""), re.I) for k in ("team_1", "team_2")):
        return "female"
    return "male"


def normalize_histories(data, mark=False, checked=None):
    match = data.get("target_match") or {}
    key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    is_marked = bool(mark and checked and data.get("cricsheet_history_target_key") == key)
    gender = target_gender(match)
    if str(match.get("format") or "").upper() not in {"T20", "T20I"}:
        return data
    for team in data.get("teams", []):
        for player in team.get("players", []):
            rows = [
                row for row in player.get("recent_matches") or []
                if str(row.get("format") or "").upper() in {"T20", "T20I"}
                and (gender == "female" or str(row.get("gender") or "").casefold() != "female")
            ][:10]
            player["recent_matches"] = rows
            player["history_target_records"] = 10
            player["history_required_records"] = 10
            sourced = [
                row for row in rows
                if row.get("match_id")
                and any(str(source).startswith("https://") for source in
                        (list(row.get("sources") or []) + [row.get("source")]))
                and isinstance(row.get("batting"), dict) and row.get("batting")
                and isinstance(row.get("bowling"), dict) and row.get("bowling")
            ]
            player["history_verified_records"] = min(10, len(sourced))
            if is_marked:
                player["history_status"] = (
                    "complete_last_10" if len(sourced) >= 10
                    else "partial_verified_history" if sourced
                    else "no_verified_records_in_checked_sources"
                )
                player["history_checked_at"] = checked
                player["history_sources_checked"] = ["Cricsheet match archives"]
                if data.get("cricket_australia_player_history_target_key") == key:
                    player["history_sources_checked"].append("Cricket Australia official scorecards")
    return data


def main():
    data = json.loads(P.read_text(encoding="utf-8"))
    checked = data.get("cricsheet_history_checked_at")
    mark = "--mark" in sys.argv and checked and data.get("cricsheet_history_target_key") == "|".join(
        str((data.get("target_match") or {}).get(k) or "") for k in ("team_1", "team_2", "date")
    )
    normalize_histories(data, mark=mark, checked=checked)
    P.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")


if __name__ == "__main__":
    main()
