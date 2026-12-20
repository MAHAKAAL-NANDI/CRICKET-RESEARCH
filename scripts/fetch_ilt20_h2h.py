#!/usr/bin/env python3
"""Load the five latest verified ILT20 H2H scorecards for the pinned final."""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA=Path("data/research.json")

def norm(value):
    value=str(value or "").strip().casefold()
    return "".join(ch for ch in value if ch.isalnum())

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target=data.get("target_match") or {}
    if not str(target.get("fixture_id") or "").startswith("ilt20-"):
        print("Non-ILT20 target; ILT20 H2H collector skipped.")
        return 0
    teams=[str(target.get("team_1") or ""),str(target.get("team_2") or "")]
    expected={norm(x) for x in teams}
    rows=target.get("ilt20_h2h_records") or []
    clean=[]
    seen=set()
    for row in rows:
        sides=[x.strip() for x in str(row.get("teams") or "").split(" vs ")]
        source=str(row.get("source") or "")
        if (len(sides)!=2 or {norm(x) for x in sides}!=expected
                or not source.startswith(("https://www.ilt20.ae/match-center/season5/",
                                          "https://www.cricbuzz.com/live-cricket-scorecard/"))
                or not all(row.get(k) for k in ("date","score","result","venue","match_id","competition"))
                or str(row.get("date"))>=str(target.get("date") or "")
                or len(str(row.get("score") or "").split(" vs ")) != 2
                or any(not (part.strip().split(" ",1)[0].split("/",1)[0].isdigit()
                            and part.strip().split(" ",1)[0].split("/",1)[-1].isdigit()
                            and "(" in part and ")" in part)
                       for part in str(row.get("score") or "").split(" vs "))
                or " won by " not in str(row.get("result") or "").casefold()):
            raise SystemExit("ILT20 H2H record failed exact-team, score, date or publisher validation.")
        match_id=str(row["match_id"])
        if match_id in seen:
            raise SystemExit("ILT20 H2H source contains duplicate match IDs.")
        seen.add(match_id)
        clean.append(dict(row))
    clean.sort(key=lambda row:row["date"],reverse=True)
    if len(clean)<5:
        raise SystemExit(f"Need five unique sourced ILT20 H2H scorecards; found {len(clean)}.")
    data["h2h_last_5"]=clean[:5]
    data["h2h_last_5_source"]="Official ILT20 match centres and Cricbuzz scorecards"
    data["h2h_last_5_checked_at"]=datetime.now(timezone.utc).isoformat()
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\\n",encoding="utf-8")
    print("Stored five unique exact-team ILT20 H2H scorecards.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
