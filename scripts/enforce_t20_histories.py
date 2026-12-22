import json, sys
from pathlib import Path

P = Path("data/research.json")
d = json.loads(P.read_text(encoding="utf-8"))
t = d.get("target_match") or {}
key = "|".join(str(t.get(k) or "") for k in ("team_1", "team_2", "date"))
checked = d.get("cricsheet_history_checked_at")
mark = "--mark" in sys.argv and checked and d.get("cricsheet_history_target_key") == key
if str(t.get("format")).upper() == "T20":
    for team in d.get("teams", []):
        for p in team.get("players", []):
            rows = [r for r in p.get("recent_matches") or []
                    if str(r.get("format")).upper() in ("T20", "T20I")
                    and r.get("gender") != "female"][:10]
            p["recent_matches"] = rows
            # Never lower the ten-appearance requirement to make an incomplete
            # player look complete. Missing appearances remain explicit gaps.
            p["history_target_records"] = 10
            p["history_required_records"] = 10
            sourced = [
                r for r in rows
                if r.get("match_id")
                and any(str(src).startswith("https://") for src in
                        (list(r.get("sources") or []) + [r.get("source")]))
                and isinstance(r.get("batting"), dict) and r.get("batting")
                and isinstance(r.get("bowling"), dict) and r.get("bowling")
            ]
            p["history_verified_records"] = min(10, len(sourced))
            if mark:
                p["history_status"] = (
                    "complete_last_10" if len(sourced) >= 10
                    else "partial_verified_history" if sourced
                    else "no_verified_records_in_checked_sources"
                )
                p["history_checked_at"] = checked
                p["history_sources_checked"] = ["Cricsheet match archives"]
                if d.get("cricket_australia_player_history_target_key") == key:
                    p["history_sources_checked"].append("Cricket Australia official scorecards")
    P.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
