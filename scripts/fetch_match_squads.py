#!/usr/bin/env python3
"""Load published SA-W vs IND-W ODI squads for this exact fixture; not an XI claim."""
import json
from datetime import datetime, timezone
from pathlib import Path
DATA=Path(__file__).resolve().parents[1]/"data"/"research.json"
SOURCE="https://www.wisden.com/series/south-africa-vs-india-w-2026/cricket-news/sa-w-vs-ind-w-odis-schedule-squads-venues-match-timings"
SQUADS={
  "South Africa Women": [
    "Laura Wolvaardt",
    "Anneke Bosch",
    "Tazmin Brits",
    "Alexandra Candler",
    "Nadine de Klerk",
    "Annerie Dercksen",
    "Marizanne Kapp",
    "Ayabonga Khaka",
    "Sinalo Jafta",
    "Karabo Meso",
    "Nonkululeko Mlaba",
    "Tumi Sekhukhune",
    "Nondumiso Shangase",
    "Caitlin Wyngaard"
  ],
  "India Women": [
    "Smriti Mandhana",
    "Shafali Verma",
    "Pratika Rawal",
    "Harmanpreet Kaur",
    "Jemimah Rodrigues",
    "Harleen Deol",
    "Richa Ghosh",
    "Yastika Bhatia",
    "Deepti Sharma",
    "Sree Charani",
    "Kranti Gaud",
    "Nandni Sharma",
    "Jintimani Kalita",
    "Sayali Satghare",
    "Prema Rawat"
  ]
}
def main():
 data=json.loads(DATA.read_text(encoding="utf-8")); match=data.get("target_match") or {}
 expected=[str(match.get("team_1") or ""),str(match.get("team_2") or "")]
 fixture_key="|".join(expected+[str(match.get("date") or "")])
 if expected != ["South Africa Women","India Women"] or str(match.get("date") or "")!="2026-12-19" or str(match.get("format") or "").upper() not in {"ODI","WODI"}:
  # Critical fail-safe: the hardcoded squad feed is fixture-scoped. Never leave
  # yesterday's/another fixture's names in research.json where downstream preview
  # renderers could mistake them for this target. Clear stale squad/XI records.
  data["teams"]=[]
  prior_xi=data.get("official_playing_xi") or {}
  if prior_xi.get("target_match_key") != fixture_key:
   data.pop("official_playing_xi",None)
  data["squad_source"]={
   "source":SOURCE,"status":"unavailable_for_target_fixture",
   "fixture_key":fixture_key,"checked_at":datetime.now(timezone.utc).isoformat(),
   "note":"This collector's static squad dataset belongs only to SA-W vs IND-W on 2026-12-19. Stale squad names were cleared; no unsupported roster will be used."
  }
  DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
  print("No sourced squad dataset for target fixture; cleared stale roster and retained fail-closed delivery.")
  return 0
 teams=[]
 for name in expected:
  if name not in SQUADS: raise SystemExit("No sourced squad list for "+name)
  players=[{"name":n,"role":"Unspecified","recent_matches":[],"history_required_records":10,"squad_source":SOURCE} for n in SQUADS[name]]
  teams.append({"name":name,"players":players,"squad_source":SOURCE,"squad_checked_at":datetime.now(timezone.utc).isoformat()})
 key="|".join(expected+[str(match.get("date") or "")])
 data["teams"]=teams
 data["squad_source"]={"source":SOURCE,"status":"published_match_squads","fixture_key":key,"checked_at":datetime.now(timezone.utc).isoformat(),"note":"Published tournament squads; not official playing XI. XI confirmation remains separately gated."}
 DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 print("Stored published squads, 14 SA-W and 15 IND-W. These are not XI confirmations.")
if __name__=="__main__": main()
