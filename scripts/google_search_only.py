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

class PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in {"script","style","noscript"}: self.skip+=1
    def handle_endtag(self,tag):
        if tag in {"script","style","noscript"} and self.skip: self.skip-=1
    def handle_data(self,data):
        if not self.skip:
            value=" ".join(data.split())
            if value: self.parts.append(value)

class Results(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items=[]; self.active=False; self.depth=0; self.current=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs); classes=set((a.get("class") or "").split())
        if tag=="div" and not self.active and ({"MjjYud","g"} & classes):
            self.active=True; self.depth=1; self.current={"title":"","snippet":"","url":""}
        elif self.active:
            if tag=="div": self.depth+=1
            if tag=="a" and not self.current["url"]:
                href=a.get("href","")
                if href.startswith("/url?"):
                    href=urllib.parse.urljoin("https://www.google.com",href)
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

class FallbackResults(HTMLParser):
    """Extract Google's classic/basic result anchors when modern containers change."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items=[]
        self.current=None
        self.last=None
        self.in_h3=0
    def _finish(self):
        if self.current and self.current["title"]:
            self.current["title"]=self.current["title"].strip()
            self.current["snippet"]=self.current["snippet"].strip()[:700]
            self.items.append(self.current)
            self.last=self.items[-1]
        self.current=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="a":
            self._finish()
            href=a.get("href","")
            if href.startswith("/url?"):
                href=urllib.parse.urljoin("https://www.google.com",href)
            if href.startswith("https://www.google.com/url?"):
                q=urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
                href=(q.get("q") or q.get("url") or [""])[0]
            host=(urllib.parse.urlsplit(href).hostname or "").casefold()
            if href.startswith("https://") and host not in {"google.com","www.google.com"}:
                self.current={"title":"","snippet":"","url":href}
            else:
                self.last=None
        elif tag=="h3" and self.current:
            self.in_h3+=1
    def handle_data(self,data):
        value=" ".join(data.split())
        if not value:
            return
        if self.current:
            if self.in_h3:
                self.current["title"]=(self.current["title"]+" "+value).strip()
            else:
                self.current["snippet"]=(self.current["snippet"]+" "+value).strip()
        elif self.last and len(self.last["snippet"])<700:
            self.last["snippet"]=(self.last["snippet"]+" "+value).strip()
    def handle_endtag(self,tag):
        if tag=="h3" and self.in_h3:
            self.in_h3-=1
        elif tag=="a":
            self._finish()

def google_search(query):
    api_key=os.environ.get("GOOGLE_CSE_API_KEY","").strip()
    cx=os.environ.get("GOOGLE_CSE_CX","").strip()
    if bool(api_key)!=bool(cx):
        raise RuntimeError("Google Programmable Search requires both GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX.")
    if api_key and cx:
        api_url="https://www.googleapis.com/customsearch/v1?"+urllib.parse.urlencode(
            {"key":api_key,"cx":cx,"q":query,"num":"10"})
        req=urllib.request.Request(api_url,headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
        try:
            with urllib.request.urlopen(req,timeout=20) as response:
                if response.status!=200:
                    raise RuntimeError("Google Programmable Search API HTTP "+str(response.status))
                payload=json.loads(response.read().decode("utf-8","replace"))
        except Exception as exc:
            message=str(exc).replace(api_key,"[redacted]")
            raise RuntimeError("Google Programmable Search API request failed: "+message) from None
        return [{"title":str(item.get("title") or ""),
                 "snippet":str(item.get("snippet") or ""),
                 "url":str(item.get("link") or "")}
                for item in payload.get("items",[])
                if str(item.get("link") or "").startswith("https://")]

    url=GOOGLE+urllib.parse.urlencode({"q":query,"num":"20","gbv":"1"})
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36","Accept":"text/html","Accept-Language":"en-US,en;q=0.9"})
    with urllib.request.urlopen(req,timeout=25) as response:
        if response.status!=200:
            raise RuntimeError("Google Search HTTP "+str(response.status))
        html=response.read().decode("utf-8","replace")
    low=html.casefold()
    challenge_terms=("unusual traffic","automated queries","recaptcha","g-recaptcha","captcha","before you continue",
      "consent.google.com","our systems have detected","not a robot","please verify","temporarily blocked","enable javascript")
    if any(x in low for x in challenge_terms):
        raise RuntimeError("Google Search returned an anti-bot, JavaScript or consent challenge page")
    parser=Results(); parser.feed(html)
    if not parser.items:
        fallback=FallbackResults(); fallback.feed(html)
        parser.items=fallback.items
    if not parser.items and not any(x in low for x in ("did not match any documents","no results found","there are no results")):
        title_match=re.search(r"<title[^>]*>(.*?)</title>",html,re.I|re.S)
        page_title=re.sub(r"<[^>]+>"," ",title_match.group(1)).strip()[:120] if title_match else "unknown"
        text_parser=PageText(); text_parser.feed(html)
        page_text=" ".join(text_parser.parts)[:350]
        diagnostics={"html_bytes":len(html),"anchor_tags":html.casefold().count("<a "),
          "h3_tags":html.casefold().count("<h3"),"modern_result_markers":html.count("MjjYud"),
          "classic_result_markers":html.count('class="g"'),"page_title":page_title,
          "visible_text_prefix":page_text}
        raise RuntimeError("Google Search HTML had no parseable result blocks: "+json.dumps(diagnostics))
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
                # One Google query per player serves both roster verification
                # and player-history discovery, reducing rate-limit pressure.
                q["player:"+team+":"+name]=[f'"{name}" "{team}" "{opponent}" T20 batting bowling scorecard squad {day} official cricket']
    q["official_xi"]=[f'"{a}" "{b}" playing XI official {day}',f'"{a}" "{b}" toss playing XI {day}']
    return q

def main():
    if not FIXTURE.exists() or not RESEARCH.exists():
        raise SystemExit("Fixture or research data missing; Google-only search not started.")
    fixture=json.loads(FIXTURE.read_text(encoding="utf-8"))
    data=json.loads(RESEARCH.read_text(encoding="utf-8"))
    raw_target=fixture.get("target_match") or {}
    target={key:raw_target.get(key) for key in ("team_1","team_2","date","time","venue","format","competition","gender") if raw_target.get(key) not in (None,"")}
    data["target_match"]=target
    plan=query_plan(data)
    # Quarantine all legacy provider-derived report rows before Google-only
    # intake. Their values and URLs are not allowed to survive as report data.
    data["h2h_last_5"]=[]
    data["venue_last_10_matches"]=[]
    data["ground_stats"]={}
    data["team_last_5"]={}
    data["same_ground_last_5"]={"verified":False,"coverage_complete":False,"by_team":{}}
    # Remove old-provider status markers and any official XI whose source
    # is not a Google Search result URL.
    for field in (
        "cricsheet_history_checked_at","cricsheet_history_version","cricsheet_history_target_key",
        "cricket_australia_player_history_checked_at","cricket_australia_player_history_version",
        "cricket_australia_player_history_target_key","fenstats_venue_checked_at","fenstats_venue_version",
        "bigballsdata_player_history_version","bigballsdata_player_history_target_key",
        "opencricket_profiles_checked_at","opencricket_profile_quota",
        "espncricinfo_direct_checked_at","espncricinfo_direct_version",
        "tigzig_odi_checked_at","tigzig_odi_version",
        "google_discovered_venue_status","google_discovered_venue_source_urls",
    ):
        data.pop(field,None)
    prior_xi=data.get("official_playing_xi") or {}
    prior_xi_source=str(prior_xi.get("source") or "")
    if not prior_xi_source.startswith("https://www.google.com/search"):
        data["official_playing_xi"]={"status":"pending",
          "target_match_key":"|".join(str(target.get(k) or "") for k in ("team_1","team_2","date")),
          "source":"","source_type":"","announced_at":None,"observed_at":None,
          "teams":{str(target.get("team_1") or ""):[],str(target.get("team_2") or ""):[]}}
    old_squad=data.get("squad_source") or {}
    old_source=str(old_squad.get("source") or "")
    if not old_source.startswith("https://www.google.com/search"):
        data["squad_source"]={"status":"unverified_source","fixture_key":"|".join(str(target.get(k) or "") for k in ("team_1","team_2","date")),
          "source":"","sources":{},"note":"Legacy non-Google squad provenance quarantined; Google Search-only squad verification is pending."}
    for team in data.get("teams",[])[:2]:
        for player in team.get("players",[]):
            player["recent_matches"]=[]
            player["batting"]={}
            player["bowling"]={}
            player["history_required_records"]=10
            player["history_verified_records"]=0
            player["history_status"]="pending_google_search_evidence"
            player["history_sources_checked"]=["Google Search"]
            player["history_checked_at"]=datetime.now(timezone.utc).isoformat()
            player["history_career_coverage"]={}
            player["role"]="Unverified"
            player["role_verified"]=False
    evidence=[]; failures={}; rate_limited=False; search_unavailable=False
    seen=set()
    max_rounds=max(1,min(int(os.environ.get("GOOGLE_SEARCH_MAX_ROUNDS","3")),20))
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
                          "result_url":row["url"],"search_engine":"Google Search",\n      "search_interface":"Google Programmable Search API" if os.environ.get("GOOGLE_CSE_API_KEY") and os.environ.get("GOOGLE_CSE_CX") else "Google public Search HTML",
                          "google_search_url":GOOGLE+urllib.parse.urlencode({"q":query}),
                          "retrieved_at":datetime.now(timezone.utc).isoformat()})
                except Exception as exc:
                    failures.setdefault(section,[]).append(str(exc)[:240])
                    if getattr(exc,"code",None)==429:
                        rate_limited=True
                        print("Google Search returned HTTP 429; stopping this research cycle to avoid further rate-limit requests.")
                        break
                    if "anti-bot or consent challenge" in str(exc) or "no parseable result blocks" in str(exc):
                        search_unavailable=True
                        print("Google Search returned an unusable page; stopping this research cycle without trying another source.")
                        break
                if rate_limited or search_unavailable:
                    break
                time.sleep(4.0)
            if rate_limited or search_unavailable:
                break
        if rate_limited or search_unavailable or new_this_round==0:
            break
    # A published-squad name is accepted only when a Google result snippet
    # from an official team/competition domain independently contains both
    # that exact player name and the exact fixture team.
    official_hosts={"cricket.com.au","bigbash.com.au","brisbaneheat.com.au","adelaidestrikers.com.au",
      "icc-cricket.com","bcci.tv","ecb.co.uk","pcb.com.pk","cricket.co.za","nzc.nz",
      "windiescricket.com","tigercricket.com.bd","srilankacricket.lk","cricketireland.ie",
      "sa20.co.za","ilt20.ae","gulfgiants.com","dubaicapitals.com"}
    verified_teams=[]
    team_sources={}
    all_squads_verified=True
    for team in data.get("teams",[])[:2]:
        team_name=str(team.get("name") or "")
        candidates=[p for p in team.get("players",[]) if str(p.get("name") or "").strip()]
        verified=[]
        for player in candidates:
            player_name=str(player.get("name") or "").strip()
            matches=[]
            for row in evidence:
                if row.get("section")!="player:"+team_name+":"+player_name:
                    continue
                host=(urllib.parse.urlsplit(str(row.get("result_url") or "")).hostname or "").casefold().rstrip(".")
                official=any(host==root or host.endswith("."+root) for root in official_hosts)
                text_value=(str(row.get("title") or "")+" "+str(row.get("snippet") or "")).casefold()
                if official and player_name.casefold() in text_value and team_name.casefold() in text_value:
                    matches.append(row)
            if matches:
                verified.append({"name":player_name,"role":"Unverified","role_verified":False,
                  "recent_matches":[],"batting":{},"bowling":{},"history_required_records":10,
                  "history_verified_records":0,"history_status":"pending_google_search_evidence",
                  "history_sources_checked":["Google Search"],"history_checked_at":datetime.now(timezone.utc).isoformat()})
                team_sources[team_name]=matches[0].get("google_search_url","")
        if len(verified)!=len(candidates) or len(verified)<11:
            all_squads_verified=False
        verified_teams.append({"name":team_name,"players":verified})
    data["teams"]=verified_teams
    fixture_key="|".join(str(target.get(k) or "") for k in ("team_1","team_2","date"))
    if all_squads_verified and len(verified_teams)==2 and all(len(t["players"])>=11 for t in verified_teams):
        data["squad_source"]={"status":"published_match_squads","fixture_key":fixture_key,
          "source":next(iter(team_sources.values()),""),"sources":team_sources,
          "checked_at":datetime.now(timezone.utc).isoformat(),
          "note":"Every published squad member was independently matched in Google Search snippets from official team/competition results; no result pages were opened."}
    else:
        data["squad_source"]={"status":"unverified_source","fixture_key":fixture_key,"source":"",
          "sources":team_sources,"checked_at":datetime.now(timezone.utc).isoformat(),
          "note":"Google Search snippets did not independently verify every published squad member; no roster is treated as complete."}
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
      "published_squads":all_squads_verified,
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
      "target_match_key":"|".join(str(target.get(k) or "") for k in ("team_1","team_2","date")),
      "rounds":rounds_completed,
      "max_rounds":max_rounds,
      "rate_limited":rate_limited,
      "search_unavailable":search_unavailable,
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
    if rate_limited: print("Google Search rate limit encountered; no fallback source was used.")
    if search_unavailable: print("Google Search HTML could not be parsed; no fallback source was used.")
    if failures:
        for section,errors in sorted(failures.items()):
            print("Google Search errors ["+section+"]: "+" | ".join(errors[:2]))
    print("No external result URL was opened; no third-party API or data provider was contacted.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
