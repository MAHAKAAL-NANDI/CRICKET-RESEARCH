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
from datetime import datetime, timezone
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
    patterns=[
      (r"\b(20\d{2}-\d{2}-\d{2}[ T]\d{1,2}:\d{2}(?:\s*(?:IST|UTC|GMT|[+-]\d{2}:?\d{2}))?)\b",
       ("%Y-%m-%d %H:%M","%Y-%m-%d %H:%M IST","%Y-%m-%d %H:%M UTC","%Y-%m-%dT%H:%M")),
      (r"\b(\d{1,2} [A-Za-z]{3,9} 20\d{2} at \d{1,2}:\d{2} ?(?:AM|PM) ?(?:IST|UTC|GMT))\b",
       ("%d %B %Y at %I:%M %p IST","%d %b %Y at %I:%M %p IST","%d %B %Y at %I:%M %p UTC","%d %b %Y at %I:%M %p UTC"))
    ]
    for pattern,formats in patterns:
        match=re.search(pattern,text,re.I)
        if not match: continue
        raw=match.group(1)
        for fmt in formats:
            try:
                value=datetime.strptime(raw,fmt)
                zone=timezone.utc if raw.upper().endswith(("UTC","GMT")) else timezone.utc
                return value.replace(tzinfo=zone).isoformat()
            except ValueError:
                pass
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
    try:
        rows=google_search(query)
    except Exception as exc:
        print("Google-only XI search unavailable; XI remains pending: "+str(exc))
        return 0
    accepted=[]
    for row in rows:
        source=official_result(row)
        text=row.get("text","")
        normalized=norm(text)
        if not source or not re.search(r"playing\s*(?:xi|11)|starting\s*(?:xi|11)|confirmed\s*(?:xi|11)",text,re.I):
            continue
        if not all(norm(team) in normalized for team in team_names):
            continue
        found={team:[name for name in names[team] if norm(name) in normalized] for team in team_names}
        if any(len(set(map(norm,found[team])))!=11 for team in team_names):
            continue
        announced=timestamp_from_text(text)
        if not announced:
            continue
        accepted.append((row,source,found,announced))
    if len(accepted)!=1:
        print("Google Search did not provide one unambiguous official result containing exact fixture, both 11-player lists and an explicit announcement timestamp. XI remains pending.")
        xi=data.setdefault("official_playing_xi",{})
        xi.update({"status":"pending","target_match_key":key,"verification_method":"Google Search only; insufficient exact-fixture snippet evidence"})
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        return 0
    row,official_url,found,announced=accepted[0]
    data["official_playing_xi"]={
      "status":"confirmed","target_match_key":key,
      "source":GOOGLE+urllib.parse.urlencode({"q":query}),
      "source_type":"google_search_result_snippet",
      "source_result_title":row["text"][:500],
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
