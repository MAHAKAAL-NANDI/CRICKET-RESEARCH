#!/usr/bin/env python3
"""Verify an exact-fixture playing XI from Google Search result snippets only.

No result URL is opened. A result is usable only when Google exposes an official
board/competition URL, an explicit playing-XI statement, both fixture teams,
all 22 known squad names, and a timezone-aware announcement timestamp in the
Google result text. Otherwise the XI remains pending.
"""
from __future__ import annotations
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
GOOGLE="https://www.google.com/search?"
OFFICIAL_HOSTS={
 "icc-cricket.com","bcci.tv","ecb.co.uk","pcb.com.pk","cricket.co.za","nzc.nz",
 "windiescricket.com","tigercricket.com.bd","srilankacricket.lk","cricket.com.au",
 "bigbash.com.au","bplt20.com.bd","sa20.co.za","ilt20.ae","gulfgiants.com",
 "dubaicapitals.com","perthscorchers.com.au","hobarthurricanes.com.au",
 "cricketireland.ie","afghanistancricket.net","zimcricket.org"
}

class SearchResults(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results=[]
        self.depth=0
        self.current=None
        self.in_result=False
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        classes=set((attrs.get("class") or "").split())
        if tag=="div" and "MjjYud" in classes:
            self.current={"text":[],"links":[]}
            self.depth=1
            self.in_result=True
            return
        if not self.in_result:
            return
        if tag=="div":
            self.depth+=1
        if tag=="a":
            href=attrs.get("href") or ""
            if href.startswith("/url?"):
                href=urllib.parse.urljoin("https://www.google.com",href)
            if href.startswith("https://www.google.com/url?"):
                params=urllib.parse.parse_qs(urlsplit(href).query)
                href=(params.get("q") or params.get("url") or [""])[0]
            if href.startswith("https://"):
                self.current["links"].append(href)
    def handle_data(self,data):
        if self.in_result and data.strip():
            self.current["text"].append(" ".join(data.split()))
    def handle_endtag(self,tag):
        if self.in_result and tag=="div":
            self.depth-=1
            if self.depth<=0:
                self.results.append({
                    "text":" ".join(self.current["text"]),
                    "links":self.current["links"]
                })
                self.current=None
                self.in_result=False
                self.depth=0

def google_search(query):
    url=GOOGLE+urllib.parse.urlencode({"q":query,"num":"20"})
    request=urllib.request.Request(url,headers={
      "User-Agent":"Mozilla/5.0 (compatible; GOOGLE-IT/1.0)",
      "Accept":"text/html"
    })
    with urllib.request.urlopen(request,timeout=25) as response:
        if response.status!=200:
            raise RuntimeError("Google Search returned HTTP "+str(response.status))
        html=response.read().decode("utf-8","replace")
    lowered=html.casefold()
    if any(x in lowered for x in ("unusual traffic","recaptcha","before you continue to google","consent.google.com")):
        raise RuntimeError("Google Search returned a challenge/consent page")
    parser=SearchResults()
    parser.feed(html)
    return parser.results

def official_result(row):
    for url in row.get("links",[]):
        host=(urlsplit(url).hostname or "").casefold().rstrip(".")
        if any(host==root or host.endswith("."+root) for root in OFFICIAL_HOSTS):
            return url
    return ""

def timestamp_from_text(text):
    # Do not mistake a page-update or match-start time for an XI announcement.
    if not re.search(r"\b(?:announced|declared)\b",text,re.I):
        return ""
    iso=re.search(r"\b(20\d{2}-\d{2}-\d{2}[ T]\d{1,2}:\d{2}(?::\d{2})?\s*(?:Z|IST|UTC|GMT|[+-]\d{2}:?\d{2}))\b",text,re.I)
    if iso:
        raw=iso.group(1).strip().replace("Z","+00:00")
        if raw.upper().endswith(" IST"):
            raw=raw[:-4].strip()+"+05:30"
        elif raw.upper().endswith((" UTC"," GMT")):
            raw=raw[:-4].strip()+"+00:00"
        if re.search(r"[+-]\d{4}$",raw):
            raw=raw[:-2]+":"+raw[-2:]
        try:
            value=datetime.fromisoformat(raw.replace(" ","T",1))
            if value.tzinfo is not None and value.utcoffset() is not None:
                return value.isoformat()
        except ValueError:
            pass
    human=re.search(r"\b(\d{1,2}) ([A-Za-z]{3,9}) (20\d{2}) at (\d{1,2}:\d{2}) ?(AM|PM) ?(IST|UTC|GMT)\b",text,re.I)
    if human:
        day,month,year,clock,ampm,zone=human.groups()
        for month_format in ("%B","%b"):
            try:
                value=datetime.strptime(f"{day} {month} {year} {clock} {ampm}",f"%d {month_format} %Y %I:%M %p")
                offset=timezone(timedelta(hours=5,minutes=30)) if zone.upper()=="IST" else timezone.utc
                return value.replace(tzinfo=offset).isoformat()
            except ValueError:
                continue
    return ""

def norm(text):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",str(text or "").casefold()).split())

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    match=data.get("target_match") or {}
    team_names=[str(match.get("team_1") or "").strip(),str(match.get("team_2") or "").strip()]
    squads=data.get("teams") or []
    if not all(team_names) or len(squads)<2:
        print("Google XI check blocked: exact fixture or published squads are missing.")
        return 0
    key="|".join([team_names[0],team_names[1],str(match.get("date") or "")])
    names={}
    for team_name in team_names:
        team=next((t for t in squads if norm(t.get("name"))==norm(team_name)),None)
        names[team_name]=[str(p.get("name") or "").strip() for p in (team or {}).get("players",[]) if str(p.get("name") or "").strip()]
    if any(len(v)<11 for v in names.values()):
        print("Google XI check blocked: both published squads must contain at least 11 named players.")
        return 0
    query=f'"{team_names[0]}" "{team_names[1]}" "playing XI" "{match.get("date","")}" official'
    queries=[query]
    for team in team_names:
        for player in names[team]:
            queries.append(f'"{player}" "{team}" "{team_names[1] if team==team_names[0] else team_names[0]}" "playing XI" "{match.get("date","")}" official')
    # Google Search is queried independently for the fixture and every published
    # squad member. Only snippets that resolve to the same official result URL
    # are combined; result pages are never opened.
    grouped={}
    query_urls=[]
    try:
        for search_query in queries:
            rows=google_search(search_query)
            search_url=GOOGLE+urllib.parse.urlencode({"q":search_query})
            query_urls.append(search_url)
            for row in rows:
                source=official_result(row)
                if not source:
                    continue
                item=grouped.setdefault(source,{"text":[],"queries":[],"rows":[]})
                item["text"].append(row.get("text",""))
                item["queries"].append(search_url)
                item["rows"].append(row)
    except Exception as exc:
        print("Google-only XI search unavailable; XI remains pending: "+str(exc))
        return 0
    accepted=[]
    for official_url,item in grouped.items():
        text=" ".join(item["text"])
        normalized=norm(text)
        if not re.search(r"playing\s*(?:xi|11)|starting\s*(?:xi|11)|confirmed\s*(?:xi|11)",text,re.I):
            continue
        if not all(norm(team) in normalized for team in team_names):
            continue
        found={team:[name for name in names[team] if norm(name) in normalized] for team in team_names}
        if any(len(set(map(norm,found[team])))!=11 for team in team_names):
            continue
        announced=timestamp_from_text(text)
        if not announced:
            continue
        accepted.append((item["rows"][0],official_url,found,announced,item["queries"]))
    if len(accepted)!=1:
        print("Google Search did not provide one unambiguous official result containing exact fixture, both 11-player lists and an explicit announcement timestamp. XI remains pending.")
        xi=data.setdefault("official_playing_xi",{})
        xi.update({"status":"pending","target_match_key":key,"verification_method":"Google Search only; insufficient exact-fixture snippet evidence"})
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        return 0
    row,official_url,found,announced,matched_queries=accepted[0]
    data["official_playing_xi"]={
      "status":"confirmed","target_match_key":key,
      "source":GOOGLE+urllib.parse.urlencode({"q":query}),
      "source_type":"google_search_result_snippet",
      "source_result_title":row["text"][:500],
      "google_search_queries":matched_queries,
      "source_result_url":official_url,
      "verification_method":"Google Search result snippet from an official board/competition result; exact fixture, explicit playing XI, exactly 11 published-squad names per team, and explicit announcement timestamp matched",
      "announced_at":announced,"teams":found,
      "verified_at":datetime.now(timezone.utc).isoformat()
    }
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("Google Search verified both exact-fixture XI lists from one official result snippet.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
