#!/usr/bin/env python3
"""Google Search-only research intake.

Only Google Search result content is ingested. Result URLs are never opened,
third-party APIs are never called, and no external page is scraped. Search
snippets are discovery evidence, not verified scorecards; strict report gates
must reject any section that cannot be proven from the available Google result.
"""
from __future__ import annotations
import json, os, re, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=Path(os.environ.get("CRICKET_FIXTURE_PATH",ROOT/"data/fixture.json"))
RESEARCH=Path(os.environ.get("CRICKET_RESEARCH_PATH",ROOT/"data/research.json"))
GOOGLE="https://www.google.com/search?"

class Results(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items=[]; self.active=False; self.depth=0; self.current=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs); classes=set((a.get("class") or "").split())
        if tag=="div" and ({"MjjYud","g"} & classes):
            self.active=True; self.depth=1; self.current={"title":"","snippet":"","url":""}
        elif self.active:
            if tag=="div": self.depth+=1
            if tag=="a" and not self.current["url"]:
                href=a.get("href","")
                if href.startswith("https://www.google.com/url?"):
                    q=urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
                    href=(q.get("q") or q.get("url") or [""])[0]
                if href.startswith("https://") and (urllib.parse.urlsplit(href).hostname or "").casefold() not in {"google.com","www.google.com"}:
                    self.current["url"]=href
    def handle_data(self,data):
        if self.active and data.strip():
            value=" ".join(data.split())
            if not self.current["title"]: self.current["title"]=value
            else: self.current["snippet"]=(self.current["snippet"]+" "+value).strip()
    def handle_endtag(self,tag):
        if self.active and tag=="div":
            self.depth-=1
            if self.depth<=0:
                if self.current and (self.current["title"] or self.current["snippet"]):
                    self.items.append(self.current)
                self.active=False; self.current=None; self.depth=0

def google_search(query):
    url=GOOGLE+urllib.parse.urlencode({"q":query,"num":"20"})
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; GOOGLE-IT/1.0)","Accept":"text/html"})
    with urllib.request.urlopen(req,timeout=25) as response:
        if response.status!=200: raise RuntimeError("Google Search HTTP "+str(response.status))
        html=response.read().decode("utf-8","replace")
    low=html.casefold()
    if any(x in low for x in ("unusual traffic","recaptcha","before you continue to google","consent.google.com")):
        raise RuntimeError("Google Search returned a challenge page")
    parser=Results(); parser.feed(html)
    return parser.items

def query_plan(data):
    m=data.get("target_match") or {}
    a=str(m.get("team_1") or "").strip(); b=str(m.get("team_2") or "").strip()
    venue=str(m.get("venue") or "").strip(); day=str(m.get("date") or "").strip()
    year=day[:4]
    q={
      "fixture":[f'"{a}" "{b}" cricket {day} {venue} fixture'],
      "h2h_last_5":[f'"{a}" "{b}" T20 head to head last five matches scorecards'],
      "venue_last_10":[f'"{venue}" T20 last ten matches scorecards before {day}'],
      "ground_stats":[f'"{venue}" T20 ground average first innings second innings highest lowest score'],
      "team_last_5_1":[f'"{a}" T20 last five matches results scorecards {year}'],
      "team_last_5_2":[f'"{b}" T20 last five matches results scorecards {year}'],
      "same_ground_last_5_1":[f'"{a}" "{venue}" T20 last five matches scorecards'],
      "same_ground_last_5_2":[f'"{b}" "{venue}" T20 last five matches scorecards'],
    }
    sides=data.get("teams",[])[:2]
    for index,side in enumerate(sides):
        team=str(side.get("name") or "")
        opponent=str((sides[1-index] if len(sides)>1 else {}).get("name") or "")
        q["published_squad:"+team]=[f'"{team}" "{opponent}" published squad {day} official cricket']
        for player in side.get("players",[]):
            name=str(player.get("name") or "").strip()
            if name:
                q["squad_candidate:"+name]=[f'"{name}" "{team}" "{opponent}" squad {day} official cricket']
                q["player:"+name]=[f'"{name}" cricket T20 batting bowling career scorecard']
    q["official_xi"]=[f'"{a}" "{b}" playing XI official {day}',f'"{a}" "{b}" toss playing XI {day}']
    return q

def main():
    if not FIXTURE.exists() or not RESEARCH.exists():
        raise SystemExit("Fixture or research data missing; Google-only search not started.")
    fixture=json.loads(FIXTURE.read_text(encoding="utf-8"))
    data=json.loads(RESEARCH.read_text(encoding="utf-8"))
    target=fixture.get("target_match") or {}
    data["target_match"]=target
    plan=query_plan(data)
    evidence=[]; failures={}
    seen=set()
    max_rounds=max(1,min(int(os.environ.get("GOOGLE_SEARCH_MAX_ROUNDS","10")),20))
    rounds_completed=0
    # Repeat every section independently until Google returns no new snippets,
    # with a hard safety cap for the hosted workflow.
    for round_no in range(1,max_rounds+1):
        rounds_completed=round_no
        new_this_round=0
        for section,queries in plan.items():
            for query in queries:
                try:
                    rows=google_search(query)
                    for row in rows:
                        key=(section,query,row["title"],row["snippet"])
                        if key in seen:
                            continue
                        seen.add(key)
                        new_this_round+=1
                        evidence.append({"section":section,"round":round_no,"query":query,
                          "title":row["title"],"snippet":row["snippet"],
                          "result_url":row["url"],"search_engine":"Google Search",
                          "google_search_url":GOOGLE+urllib.parse.urlencode({"q":query}),
                          "retrieved_at":datetime.now(timezone.utc).isoformat()})
                except Exception as exc:
                    failures.setdefault(section,[]).append(str(exc)[:240])
                time.sleep(0.4)
        if new_this_round==0:
            break
    # Google snippets are discovery evidence, not structured scorecards. They
    # never become innings, player figures or venue metrics by inference.
    google_url_prefix="https://www.google.com/search"
    def google_sourced(row):
        source=str(row.get("source_url") or row.get("source") or "")
        return source.startswith(google_url_prefix)
    teams=data.get("teams",[])[:2]
    ground=data.get("ground_stats") or {}
    required_data={
      "fixture":bool(data.get("target_match")),
      "h2h_last_5":len([r for r in data.get("h2h_last_5",[]) if google_sourced(r)])>=5,
      "venue_last_10":len([r for r in data.get("venue_last_10_matches",[]) if google_sourced(r)])>=10,
      "ground_stats":all(ground.get(k) is not None for k in
        ("average_first_innings","average_second_innings","highest_innings","lowest_completed_innings","highest_successful_chase","lowest_successful_defence")),
      "team_last_5":all(len([r for r in ((data.get("team_last_5") or {}).get(t.get("name")) or []) if google_sourced(r)])>=5 for t in teams),
      "same_ground_last_5":all(len([r for r in (((data.get("same_ground_last_5") or {}).get("by_team") or {}).get(t.get("name")) or []) if google_sourced(r)])>=5 for t in teams),
      "player_histories":all(len([r for r in (p.get("recent_matches") or []) if google_sourced(r)])>=10 for t in teams for p in t.get("players",[])),
    }
    incomplete=[key for key,value in required_data.items() if not value]
    unique={(row["section"],row["query"],row["title"],row["snippet"]):row for row in evidence}
    data["google_search_only"]={
      "policy":"google_search_only_no_external_page_fetch_no_apis",
      "search_engine":"Google Search",
      "rounds":rounds_completed,
      "max_rounds":max_rounds,
      "queries_by_section":plan,
      "evidence":list(unique.values()),
      "failures":failures,
      "required_sections_complete":not incomplete,
      "incomplete_sections":incomplete,
      "checked_at":datetime.now(timezone.utc).isoformat(),
      "note":"Google snippets are discovery evidence only. No third-party result URL was opened. A section is complete only when structured records independently exist with Google Search provenance; snippets alone never become scorecards or player statistics."
    }
    RESEARCH.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("Google Search-only research complete: "+str(len(plan))+" independent sections, "+str(len(unique))+" unique snippets across "+str(rounds_completed)+" rounds.")
    print("Structured report completeness: "+("complete" if not incomplete else "NOT COMPLETE: "+", ".join(incomplete)))
    if failures:
        for section,errors in sorted(failures.items()):
            print("Google Search errors ["+section+"]: "+" | ".join(errors[:2]))
    print("No external result URL was opened; no third-party API or data provider was contacted.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
