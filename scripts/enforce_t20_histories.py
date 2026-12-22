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
            p["history_required_records"] = 10
            p.pop("history_status", None)
            if mark and len(rows) < 10:
                sources = ["Cricsheet match archives"]
                if d.get("cricket_australia_player_history_target_key") == key:
                    sources.append("Cricket Australia official scorecards")
                p["history_required_records"] = len(rows)
                p["history_status"] = ("partial_verified_history" if rows
                                       else "no_verified_records_in_checked_sources")
                p["history_checked_at"] = checked
                p["history_sources_checked"] = sources
    P.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
