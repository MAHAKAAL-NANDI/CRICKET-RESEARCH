#!/usr/bin/env python3
"""Fixture-scoped collector for official BBL, BPL and SA20 fixture pages."""
import json, re, sys, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from html import unescape

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
# Cricket Australia's official series page exposes match cards and exact Match Centre links.
SITES={
 "bbl":"https://www.cricket.com.au/matches/series/CA%3A4691/kfc-big-bash-league-2026-27",
 "bpl":"https://www.bplt20.com.bd/",
 "sa20":"https://www.sa20.co.za/matches",
}
UA="Mozilla/5.0 (compatible; NandiCricketResearch/1.0)"

class Parser(HTMLParser):
 def __init__(self):
  super().__init__(); self.jsonld=[]; self.text=[]; self.skip=0; self.capture=False; self.buf=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag in ("script","style","noscript"):
   self.skip+=1
   if tag=="script" and "ld+json" in str(a.get("type","")).casefold(): self.capture=True; self.buf=[]
 def handle_endtag(self,tag):
  if tag in ("script","style","noscript") and self.skip: self.skip-=1
  if tag=="script" and self.capture:
   try: self.jsonld.append(json.loads("".join(self.buf)))
   except (ValueError,TypeError): pass
   self.capture=False
 def handle_data(self,data):
  if self.capture: self.buf.append(data)
  elif not self.skip:
   s=" ".join(data.split())
   if s: self.text.append(s)

def norm(v): return re.sub(r"[^a-z0-9]+","",str(v or "").casefold())
def flatten(x):
 if isinstance(x,list):
  for y in x: yield from flatten(y)
 elif isinstance(x,dict):
  yield x
  if x.get("@graph"): yield from flatten(x["@graph"])
def fetch(url):
 req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"text/html,application/xhtml+xml"})
 with urllib.request.urlopen(req,timeout=25) as res:
  host=(urlparse(res.geturl()).hostname or "").casefold(); expected=urlparse(url).hostname
  if res.status!=200 or not (host==expected or host.endswith("."+expected)): raise ValueError("redirected outside official host")
  raw=res.read(4_000_000).decode("utf-8","replace")
 p=Parser(); p.feed(raw); p.raw=raw; return p
def team_names(obj):
 out=[]
 for key in ("homeTeam","awayTeam","competitor","performer"):
  val=obj.get(key)
  for item in (val if isinstance(val,list) else [val]):
   if isinstance(item,dict) and item.get("name"): out.append(str(item["name"]))
 return out
def bbl_cards(page, wanted):
 """Parse rendered Cricket Australia fixture cards; never infer a result or XI."""
 raw=getattr(page,"raw","")
 found=[]
 for match in re.finditer(r"""<a\b(?=[^>]*class=["'][^"']*o-match-card__link)[^>]*>""",raw,re.I):
  tag=match.group(0)
  href=re.search(r"""href=["']([^"']+)["']""",tag,re.I)
  label=re.search(r"""aria-label=["']([^"']+)["']""",tag,re.I)
  if not href or not label: continue
  decoded=unescape(label.group(1))
  teams=re.match(r"(.+?)\s+versus\s+(.+?)\.\s",decoded,re.I)
  date=re.search(r"match starts on (.+?)(?: at |$)",decoded,re.I)
  if not teams or not wanted.issubset({norm(teams.group(1)),norm(teams.group(2))}): continue
  tail=raw[match.end():]
  card=re.split(r"</li>",tail,maxsplit=1,flags=re.I)[0]
  venue=re.search(r"""o-match-card__match-details-location[^>]*>(.*?)</span>""",card,re.I|re.S)
  venue_text=" ".join(re.sub(r"<[^>]+>"," ",venue.group(1)).split()) if venue else None
  found.append({"teams":teams.group(1)+" vs "+teams.group(2),"date":date.group(1) if date else None,
   "venue":venue_text,"source_url":href.group(1),"match_label":decoded})
 return found
def sa20_embedded_matches(page, wanted):
 """Parse escaped SA20 fixture payload blocks, filtering exact teams and current season."""
 raw=getattr(page,"raw","")
 # Serialized payloads contain multiple levels of escaped quotes. Removing
 # escape slashes exposes JSON-style key/value text for conservative extraction.
 clean=unescape(raw).replace(chr(92), "")
 chunks=re.split(r'"match_id"\s*:\s*"',clean)
 found=[]
 for chunk in chunks[1:]:
  def field(name):
   m=re.search(r'"'+re.escape(name)+r'"\s*:\s*"([^"]*)"',chunk)
   return m.group(1) if m else None
  mid=chunk.split('"',1)[0]
  season=field("comp_season") or field("season")
  t1=field("team1_name"); t2=field("team2_name")
  date=field("start_date"); venue=field("ground_name")
  if not t1 or not t2 or not date: continue
  if wanted!={norm(t1),norm(t2)}: continue
  target_year=date[:4]
  if season and target_year not in season and target_year[-2:] not in season: continue
  found.append({"teams":t1+" vs "+t2,"date":date,"venue":venue,
    "source_url":"https://www.sa20.co.za/matches/fixtures","match_id":mid})
 return found
def collect(data,get=fetch):
 m=data.get("target_match") or {}; wanted={norm(m.get("team_1")),norm(m.get("team_2"))}-{""}
 if len(wanted)!=2: print("No complete target fixture; skipped."); return 0,[]
 records=[]; errors=[]
 for provider,url in SITES.items():
  try:
   page=get(url); before=len(records)
   if provider=="bbl":
    for card in bbl_cards(page,wanted):
     source=card["source_url"]
     if source.startswith("/"): source="https://www.cricket.com.au"+source
     records.append({"record_type":"fixture","teams":card["teams"],"date":card["date"],
      "venue":card["venue"],"result":None,"source":source,"source_url":source,
      "sources":[{"provider":"bbl","url":source},{"provider":"cricket_australia","url":url}],
      "verification_status":"official_fixture_listing","competition":"BBL",
      "checked_at":datetime.now(timezone.utc).isoformat()})
   # SA20 fixture records from the official embedded payload; exact teams/date only.
   if provider=="sa20":
    for card in sa20_embedded_matches(page,wanted):
     records.append({"record_type":"fixture","teams":card["teams"],"date":card["date"],
      "venue":card["venue"],"result":None,"source":url,"source_url":url,
      "sources":[{"provider":"sa20","url":url}],"match_id":card["match_id"],
      "verification_status":"official_fixture_listing","competition":"SA20",
      "checked_at":datetime.now(timezone.utc).isoformat()})
   # SA20 and any BPL pages with structured data: accept only exact target fixture competitors.
   for block in page.jsonld:
    for obj in flatten(block):
     typ=obj.get("@type",[]); typ=[typ] if isinstance(typ,str) else typ
     if not any(str(t).casefold() in ("sportsevent","event") for t in typ): continue
     names=team_names(obj)
     if not wanted.issubset({norm(n) for n in names}): continue
     loc=obj.get("location") or {}
     source=obj.get("url") or url
     records.append({"record_type":"fixture","teams":" vs ".join(names[:2]),"date":obj.get("startDate"),
      "venue":loc.get("name") if isinstance(loc,dict) else None,"result":obj.get("description") or obj.get("name"),
      "source":source,"source_url":source,"sources":[{"provider":provider,"url":source}],
      "verification_status":"official_page_structured_event","competition":provider.upper(),
      "checked_at":datetime.now(timezone.utc).isoformat()})
  except Exception as exc: errors.append(provider+": "+str(exc)[:180])
 # De-duplicate same official fixture surfaced in both card and structured metadata.
 unique={}
 for row in records:
  key=(row.get("competition"),norm(row.get("teams")),str(row.get("date") or "")[:10])
  unique.setdefault(key,row)
 records=list(unique.values())
 # If every official endpoint failed, retain the last verified snapshot instead of
 # replacing it with an empty list. A successful fetch with no matching fixture
 # is different: it is a valid empty result for the current target.
 if not records and len(errors)==len(SITES):
  retained=data.get("official_league_records") or []
  data["official_league_sources_status"]="refresh_failed_retained_previous" if retained else "unavailable"
  data["official_league_sources_checked_at"]=datetime.now(timezone.utc).isoformat()
  return len(retained),errors
 data["official_league_records"]=records
 data["official_league_sources_checked_at"]=datetime.now(timezone.utc).isoformat()
 data["official_league_sources_status"]="records_found" if records else "no_structured_fixture_data"
 return len(records),errors
def main():
 data=json.loads(DATA.read_text(encoding="utf-8")); count,errors=collect(data)
 DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
 print("Official BBL/BPL/SA20 fixture records: "+str(count))
 for e in errors: print("Warning: "+e,file=sys.stderr)
 return 0
if __name__=="__main__": raise SystemExit(main())
