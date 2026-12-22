#!/usr/bin/env python3
"""Fixture-scoped structured-data collector for official BBL, BPL and SA20 sites."""
import json, re, sys, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
SITES={"bbl":"https://www.bigbash.com.au/matches","bpl":"https://www.bplt20.com.bd/","sa20":"https://www.sa20.co.za/matches"}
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
 p=Parser(); p.feed(raw); return p
def team_names(obj):
 out=[]
 for key in ("homeTeam","awayTeam","competitor","performer"):
  val=obj.get(key)
  for item in (val if isinstance(val,list) else [val]):
   if isinstance(item,dict) and item.get("name"): out.append(str(item["name"]))
 return out
def collect(data,get=fetch):
 m=data.get("target_match") or {}; wanted={norm(m.get("team_1")),norm(m.get("team_2"))}-{""}
 if len(wanted)!=2: print("No complete target fixture; skipped."); return 0,[]
 records=[]; errors=[]
 for provider,url in SITES.items():
  try:
   page=get(url); before=len(records)
   for block in page.jsonld:
    for obj in flatten(block):
     typ=obj.get("@type",[]); typ=[typ] if isinstance(typ,str) else typ
     if not any(str(t).casefold() in ("sportsevent","event") for t in typ): continue
     names=team_names(obj)
     if not wanted.issubset({norm(n) for n in names}): continue
     loc=obj.get("location") or {}
     records.append({"record_type":"match","teams":" vs ".join(names[:2]),"date":obj.get("startDate"),
      "venue":loc.get("name") if isinstance(loc,dict) else None,"result":obj.get("description") or obj.get("name"),
      "source":url,"source_url":url,"sources":[{"provider":provider,"url":url}],
      "verification_status":"official_page_structured_event","competition":provider.upper(),
      "checked_at":datetime.now(timezone.utc).isoformat()})
   # Keep no invented scorecard. Text-only presence is not enough to create a match record.
  except Exception as exc: errors.append(provider+": "+str(exc)[:180])
 data["official_league_records"]=records
 data["official_league_sources_checked_at"]=datetime.now(timezone.utc).isoformat()
 data["official_league_sources_status"]="records_found" if records else "no_structured_fixture_data"
 return len(records),errors
def main():
 data=json.loads(DATA.read_text(encoding="utf-8")); count,errors=collect(data)
 DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\\n",encoding="utf-8")
 print("Official BBL/BPL/SA20 structured fixture records: "+str(count))
 for e in errors: print("Warning: "+e,file=sys.stderr)
 return 0
if __name__=="__main__": raise SystemExit(main())
