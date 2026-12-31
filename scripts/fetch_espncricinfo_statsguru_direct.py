#!/usr/bin/env python3
"""Fetch all-T20 innings logs directly from public ESPNcricinfo Statsguru pages."""
import json, os, re, sys, tempfile, threading, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from scripts.espn_profile_registry import PLAYER_IDS, norm as registry_name_key
from scripts.espn_failure_diagnostics import build_espn_failure_view, STATSGURU_FAILURES_KEY
from scripts.history_provenance import is_complete_history_provenance

# Legacy direct-name aliases remain for historical records not in the shared registry.
LEGACY_PLAYER_IDS={"Wahidullah Zadran":"1411737","Tom Moores":"788101"}
PLAYER_META_URL="https://raw.githubusercontent.com/robjhyndman/cricketdata/master/data/player_meta.rda"
PLAYER_META_ROWS=None
PLAYER_META_LOCK=threading.Lock()

def name_key(value):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",str(value or "").casefold()).split())

def find_id_in_meta(name, rows):
    wanted=name_key(name)
    exact_ids=set()
    alias_ids=set()
    for row in rows or []:
        if not hasattr(row,"get"): continue
        candidates=[row.get("full_name"),row.get("name"),row.get("unique_name")]
        exact=any(name_key(candidate)==wanted for candidate in candidates)
        alias=not exact and any(stats_guru_name_match(name,candidate) for candidate in candidates if candidate not in (None,""))
        if not exact and not alias: continue
        value=row.get("cricinfo_id") or row.get("ID") or row.get("id")
        if value in (None,"") or str(value).casefold()=="nan": continue
        player_id=str(int(value)) if str(value).replace(".","",1).isdigit() else str(value)
        (exact_ids if exact else alias_ids).add(player_id)
    if len(exact_ids)==1: return next(iter(exact_ids))
    if exact_ids: return None
    return next(iter(alias_ids)) if len(alias_ids)==1 else None

def load_player_meta_rows():
    global PLAYER_META_ROWS
    if PLAYER_META_ROWS is not None: return PLAYER_META_ROWS
    with PLAYER_META_LOCK:
        if PLAYER_META_ROWS is not None: return PLAYER_META_ROWS
        request=urllib.request.Request(PLAYER_META_URL,headers={"User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(request,timeout=90) as response:
            raw=response.read()
        import pyreadr
        with tempfile.NamedTemporaryFile(suffix=".rda",delete=False) as handle:
            handle.write(raw); path=handle.name
        try:
            objects=pyreadr.read_r(path)
            frame=next(iter(objects.values()))
            if hasattr(frame,"to_dicts"):
                PLAYER_META_ROWS=frame.to_dicts()
            else:
                PLAYER_META_ROWS=frame.to_dict("records")
        finally:
            try: os.unlink(path)
            except OSError: pass
        print("Loaded ESPNcricinfo player ID metadata rows: "+str(len(PLAYER_META_ROWS)))
        return PLAYER_META_ROWS

class StatsTables(HTMLParser):
    """Collect rows from every HTML table, including nested Statsguru layouts."""
    def __init__(self):
        super().__init__(); self.tables=[]; self.table_stack=[]; self.row_stack=[]; self.cell_stack=[]
    def handle_starttag(self,tag,attrs):
        if tag=="table":
            self.table_stack.append([]); self.row_stack.append(None); self.cell_stack.append(None)
        elif self.table_stack and tag=="tr":
            self.row_stack[-1]=[]
        elif self.table_stack and tag in ("th","td"):
            self.cell_stack[-1]=[]
    def handle_data(self,data):
        if self.cell_stack and self.cell_stack[-1] is not None:
            self.cell_stack[-1].append(data)
    def handle_endtag(self,tag):
        if self.table_stack and tag in ("th","td") and self.cell_stack[-1] is not None:
            row=self.row_stack[-1]
            if row is not None: row.append(" ".join(" ".join(self.cell_stack[-1]).split()))
            self.cell_stack[-1]=None
        elif self.table_stack and tag=="tr" and self.row_stack[-1] is not None:
            row=self.row_stack[-1]
            if row: self.table_stack[-1].append(row)
            self.row_stack[-1]=None
        elif tag=="table" and self.table_stack:
            table=self.table_stack.pop(); self.row_stack.pop(); self.cell_stack.pop()
            if table: self.tables.append(table)

class PlayerIdentityParser(HTMLParser):
    """Capture visible title/heading identity before accepting Statsguru rows."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.identity_text=[]
        self._capture=None
    def handle_starttag(self,tag,attrs):
        if tag in ("title","h1"):
            self._capture=tag
    def handle_data(self,data):
        if self._capture:
            value=" ".join(str(data or "").split())
            if value:
                self.identity_text.append(value)
    def handle_endtag(self,tag):
        if tag==self._capture:
            self._capture=None


def statsguru_identity_name_matches(identity_value, requested_name):
    """Match the exact leading player name plus a small known page-label suffix."""
    wanted=registry_name_key(requested_name)
    value=str(identity_value or "").strip()
    # ESPN titles commonly separate the player identity from site/page labels.
    leading=re.split(r"\s*[|–—:]\s*|\s+-\s+",value,maxsplit=1)[0]
    normalized=registry_name_key(leading)
    if normalized==wanted:
        return True
    return normalized in {wanted+"profile",wanted+"home",wanted+"statsguru"}


class PlayerSearchParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.current=None; self.anchors=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            href=dict(attrs).get("href") or ""
            match=re.search(r"/ci/engine/player/(\d+)",href)
            if match: self.current={"id":match.group(1),"name":[]}
    def handle_data(self,data):
        if self.current is not None: self.current["name"].append(data)
    def handle_endtag(self,tag):
        if tag=="a" and self.current is not None:
            self.current["name"]=" ".join(" ".join(self.current["name"]).split())
            self.anchors.append(self.current); self.current=None

def fetch(url):
    """Fetch ESPN directly; do not proxy or circumvent provider access/rate limits."""
    req=urllib.request.Request(url,headers={
        "User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept":"text/html,application/xhtml+xml",
        "Accept-Language":"en-US,en;q=0.9",
        "Referer":"https://www.espncricinfo.com/",
    })
    try:
        with urllib.request.urlopen(req,timeout=90) as response:
            return response.read().decode("utf-8","replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            reason="unauthorized"
        elif exc.code == 403:
            reason="provider access blocked"
        elif exc.code == 429:
            reason="rate limited"
        elif exc.code == 503:
            reason="provider unavailable"
        else:
            raise
        raise RuntimeError(
            f"ESPN Statsguru {reason} (HTTP {exc.code}); direct request stopped without proxy fallback."
        ) from exc

def stats_guru_name_match(query_name,candidate_name):
    """Match ESPN's abbreviated initials only when the surname and initials align."""
    target=name_key(query_name).split()
    candidate=name_key(candidate_name).split()
    if len(target)<2 or len(candidate)<2 or target[-1]!=candidate[-1]:
        return False
    target_first=target[0]
    candidate_first=candidate[0]
    if not candidate_first or candidate_first[0]!=target_first[0]:
        return False
    target_middle=target[1:-1]
    candidate_middle=candidate[1:-1]
    if not target_middle:
        return all(token and token[0].isalpha() for token in candidate_middle)
    if len(target_middle)!=len(candidate_middle):
        return False
    return all(t==c or (c and c[0]==t[0]) for t,c in zip(target_middle,candidate_middle))

class GooglePlayerSearchParser(HTMLParser):
    """Extract ESPN player IDs from Google result links, never from snippets as stats."""
    def __init__(self):
        super().__init__(); self.current=None; self.anchors=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            href=dict(attrs).get("href") or ""
            if href.startswith("/url?"):
                params=urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
                href=(params.get("q") or params.get("url") or [""])[0]
            parsed=urllib.parse.urlsplit(href)
            host=(parsed.hostname or "").casefold()
            match=re.search(r"/ci/engine/player/(\d+)",parsed.path)
            if parsed.scheme=="https" and host in {"stats.espncricinfo.com","www.espncricinfo.com"} and match:
                self.current={"id":match.group(1),"name":[]}
    def handle_data(self,data):
        if self.current is not None: self.current["name"].append(data)
    def handle_endtag(self,tag):
        if tag=="a" and self.current is not None:
            self.current["name"]=" ".join(" ".join(self.current["name"]).split())
            self.anchors.append(self.current); self.current=None


def resolve_player_id_google(name):
    """Last-resort Google discovery of an ESPN player profile; stats still come from Statsguru."""
    query=urllib.parse.urlencode({"q":'site:stats.espncricinfo.com/ci/engine/player "'+str(name or "").strip()+'"',"num":"10"})
    url="https://www.google.com/search?"+query
    html=fetch(url)
    lowered=str(html or "").casefold()
    if any(term in lowered for term in ("unusual traffic","recaptcha","captcha","consent.google.com")):
        raise RuntimeError("Google player-ID discovery was blocked by a challenge.")
    parser=GooglePlayerSearchParser(); parser.feed(html)
    wanted=" ".join(str(name or "").casefold().split())
    candidates=[row for row in parser.anchors
                if " ".join(str(row.get("name") or "").casefold().split())==wanted
                or wanted in " ".join(str(row.get("name") or "").casefold().split())
                or stats_guru_name_match(name,row.get("name"))]
    ids={row["id"] for row in candidates}
    if len(ids)!=1:
        raise RuntimeError("Google did not identify one unambiguous ESPN player profile for "+str(name)+".")
    resolved=next(iter(ids))
    print("Resolved ESPNcricinfo ID via last-resort Google discovery: "+str(name)+" -> "+resolved)
    return resolved


def resolve_player_id(name):
    """Resolve ESPN ID from metadata, direct Statsguru search, then Google as final discovery fallback."""
    try:
        meta_id=find_id_in_meta(name,load_player_meta_rows())
    except Exception as exc:
        meta_id=None
        print("ESPN public player metadata unavailable; continuing to direct lookup: "+str(exc),file=sys.stderr)
    if meta_id:
        print("Resolved ESPNcricinfo ID from public metadata registry: "+str(name)+" -> "+meta_id)
        return meta_id
    registered_id=PLAYER_IDS.get(registry_name_key(name)) or LEGACY_PLAYER_IDS.get(str(name or "").strip())
    if registered_id:
        print("Resolved ESPNcricinfo ID from verified local profile registry: "+str(name)+" -> "+str(registered_id))
        return str(registered_id)
    print("No exact ESPN metadata name match; attempting public Statsguru search for "+str(name))
    query=urllib.parse.quote(str(name or "").strip())
    url="https://stats.espncricinfo.com/ci/engine/stats/analysis.html?search="+query+";template=analysis"
    try:
        html=fetch(url)
        parser=PlayerSearchParser(); parser.feed(html)
        wanted=" ".join(str(name or "").casefold().split())
        exact=[row for row in parser.anchors if " ".join(str(row.get("name") or "").casefold().split())==wanted]
        candidates=exact or [row for row in parser.anchors if stats_guru_name_match(name,row.get("name"))]
        ids={row["id"] for row in candidates}
        if len(ids)==1:
            resolved=next(iter(ids))
            matched_name=next((str(row.get("name") or "") for row in candidates if row["id"]==resolved),"")
            print("Resolved ESPNcricinfo ID by Statsguru name match: "+str(name)+" ["+matched_name+"] -> "+resolved)
            return resolved
    except Exception as exc:
        print("Direct Statsguru player lookup failed; trying Google discovery: "+str(exc),file=sys.stderr)
    return resolve_player_id_google(name)

def stats_url(pid,kind):
    query=urllib.parse.urlencode({"class":"6","template":"results","type":kind,"view":"innings","size":"200"})
    return f"https://stats.espncricinfo.com/ci/engine/player/{pid}.html?{query}"

def parse_date(value):
    for fmt in ("%d %b %Y","%d %B %Y","%Y-%m-%d"):
        try: return datetime.strptime(value.strip(),fmt).date().isoformat()
        except ValueError: pass
    return ""

def get_rows(html,source_url,kind):
    if "no records available to match this query" in str(html).casefold():
        return []
    parser=StatsTables(); parser.feed(html)
    for table in parser.tables:
        if not table: continue
        header=[re.sub(r"[^a-z0-9]+"," ",x.casefold()).strip() for x in table[0]]
        if any("start date" in x or x=="date" for x in header) and any("opposition" in x for x in header):
            rows=[]
            for cells in table[1:]:
                if len(cells)<len(header): continue
                row=dict(zip(header,cells))
                date_value=next((v for k,v in row.items() if "start date" in k or k=="date"),"")
                date=parse_date(date_value)
                opposition=next((v for k,v in row.items() if "opposition" in k),"")
                ground=next((v for k,v in row.items() if "ground" in k),"")
                if not date or not opposition: continue
                def val(*terms):
                    return next((v for k,v in row.items() if any(t in k for t in terms)),"")
                batting={"runs":val("runs"),"balls":val("balls"),"fours":val("4s","fours"),"sixes":val("6s","sixes")} if kind=="batting" else {}
                bowling={"overs":val("overs"),"maidens":val("maidens"),"runs":val("runs conceded","runs"),"wickets":val("wickets"),"economy":val("economy")} if kind=="bowling" else {}
                rows.append({"date":date,"opponent":opposition,"venue":ground,
                    "batting":batting,"bowling":bowling,"format":"T20","source":source_url,
                    "sources":[source_url],"competition":"T20 all competitions"})
            return rows
    if kind=="bowling":
        # Many batters have no recorded T20 bowling innings; this is a valid zero-sample panel.
        return []
    header_samples=[table[0] for table in parser.tables if table][:8]
    html_preview=re.sub(r"\\s+"," ",str(html)[:700])
    raise RuntimeError("Statsguru batting innings table not found; parsed table headers="+repr(header_samples)+"; HTML preview="+repr(html_preview)+".")

def load_player(player, before_date=None):
    name=player.get("name") or ""
    pid=str(player.get("espncricinfo_id") or PLAYER_IDS.get(registry_name_key(name)) or LEGACY_PLAYER_IDS.get(name) or "")
    if not pid:
        pid=resolve_player_id(name)
    batting_url=stats_url(pid,"batting")
    bowling_url=stats_url(pid,"bowling")
    batting_html=fetch(batting_url)
    if "this page is under maintenance" in str(batting_html or "").casefold():
        raise RuntimeError("ESPN Statsguru source returned its maintenance page; player innings rows are unavailable.")
    identity=PlayerIdentityParser()
    identity.feed(str(batting_html or ""))
    if not any(statsguru_identity_name_matches(value,name) for value in identity.identity_text):
        raise RuntimeError("Statsguru page identity did not verify requested player "+str(name))
    batting=get_rows(batting_html,batting_url,"batting")
    bowling=get_rows(fetch(bowling_url),bowling_url,"bowling")
    if before_date:
        batting=[row for row in batting if str(row.get("date") or "") < str(before_date)]
        bowling=[row for row in bowling if str(row.get("date") or "") < str(before_date)]
    if not batting and not bowling:
        raise RuntimeError("Statsguru returned no T20 batting or bowling appearances.")
    merged={}
    for row in batting+bowling:
        key="|".join((row["date"]," ".join(str(row["opponent"] or "").casefold().split())))
        rec=merged.setdefault(key,{"date":row["date"],"opponent":row["opponent"],"venue":row.get("venue") or "",
            "format":"T20","competition":"T20 all competitions","source":row.get("source") or (batting_url if batting else bowling_url),
            "sources":[],"batting":{},"bowling":{}})
        if row.get("venue") and not rec.get("venue"): rec["venue"]=row["venue"]
        for source in row.get("sources") or [row.get("source")]:
            if source and source not in rec["sources"]: rec["sources"].append(source)
        if any(v not in (None,"") for v in row["batting"].values()): rec["batting"].update({k:v for k,v in row["batting"].items() if v not in (None,"")})
        if any(v not in (None,"") for v in row["bowling"].values()): rec["bowling"].update({k:v for k,v in row["bowling"].items() if v not in (None,"")})
    return name,pid,sorted(merged.values(),key=lambda x:x["date"],reverse=True)[:10]

def finalize_history_rows(records, before_date=None):
    """Fill discipline statuses and count only sourced pre-fixture T20 records."""
    eligible=[r for r in records if not before_date or str(r.get("date") or "") < str(before_date)]
    ordered=sorted(eligible,key=lambda x:x.get("date") or "",reverse=True)[:10]
    for record in ordered:
        record.setdefault("gender","male")
        record.setdefault("format","T20")
        if not isinstance(record.get("batting"),dict) or not record.get("batting"):
            record["batting"]={"status":"did_not_bat"}
        if not isinstance(record.get("bowling"),dict) or not record.get("bowling"):
            record["bowling"]={"status":"did_not_bowl"}
        record.setdefault("sources",[])
        if record.get("source") and record["source"] not in record["sources"]:
            record["sources"].append(record["source"])
    verified=[r for r in ordered if re.fullmatch(r"espn_scorecard:\d+",str(r.get("match_id") or ""))
              and "full-scorecard" in str(r.get("source") or "").casefold()
              and isinstance(r.get("batting"),dict) and r["batting"]
              and isinstance(r.get("bowling"),dict) and r["bowling"]
              and any(str(u).startswith("https://") for u in
                      (list(r.get("sources") or [])+[r.get("source")]))]
    return ordered,len(verified)





def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    def unique_history_count(player):
        keys={(str(r.get("date") or ""), " ".join(str(r.get("opponent") or "").casefold().split()))
              for r in (player.get("recent_matches") or [])}
        keys.discard(("", ""))
        return len(keys)
    players=[p for team in data.get("teams",[])[:2] for p in team.get("players",[])
             if unique_history_count(p)<int(p.get("history_required_records",10))]
    if not players:
        print("No mapped player history gaps for direct Statsguru; skipped.")
        data[STATSGURU_FAILURES_KEY]={}
        data["espncricinfo_direct_failures"]=build_espn_failure_view(data)
        data["espncricinfo_direct_checked_at"]=datetime.now(timezone.utc).isoformat()
        data["espncricinfo_direct_version"]=14
        DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        return
    successes=0
    failures={}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(load_player,p,str((data.get("target_match") or {}).get("date") or "")):p for p in players}
        for future in as_completed(futures):
            player=futures[future]
            try:
                name,pid,rows=future.result()
                player["espncricinfo_id"]=pid
                existing={}
                def history_key(item):
                    return "|".join((str(item.get("date") or ""), " ".join(str(item.get("opponent") or "").casefold().split())))
                def merge_stat(target, incoming):
                    for key,value in (incoming or {}).items():
                        if value not in (None,"") and target.get(key) in (None,""):
                            target[key]=value
                for item in player.get("recent_matches") or []:
                    key=history_key(item)
                    prior=existing.setdefault(key,{})
                    for field in ("date","opponent","venue","format","competition","source","match_id"):
                        if item.get(field) and not prior.get(field): prior[field]=item[field]
                    prior.setdefault("sources",[])
                    for source in [item.get("source")]+list(item.get("sources") or []):
                        if source and source not in prior["sources"]: prior["sources"].append(source)
                    if prior.get("source") and prior["source"] not in prior["sources"]: prior["sources"].append(prior["source"])
                    prior.setdefault("batting",{}); prior.setdefault("bowling",{})
                    merge_stat(prior["batting"],item.get("batting"))
                    merge_stat(prior["bowling"],item.get("bowling"))
                for item in rows:
                    key=history_key(item)
                    prior=existing.setdefault(key,{})
                    for field in ("date","opponent","venue","format","competition","source","match_id"):
                        if item.get(field) and not prior.get(field): prior[field]=item[field]
                    prior.setdefault("sources",[])
                    for source in [item.get("source")]+list(item.get("sources") or []):
                        if source and source not in prior["sources"]: prior["sources"].append(source)
                    if prior.get("source") and prior["source"] not in prior["sources"]: prior["sources"].append(prior["source"])
                    prior.setdefault("batting",{}); prior.setdefault("bowling",{})
                    merge_stat(prior["batting"],item.get("batting"))
                    merge_stat(prior["bowling"],item.get("bowling"))
                ordered,_=finalize_history_rows(list(existing.values()),str((data.get("target_match") or {}).get("date") or ""))
                verified_count=sum(1 for record in ordered
                    if is_complete_history_provenance(record)
                    and str(record.get("opponent") or "").strip()
                    and isinstance(record.get("batting"),dict) and bool(record.get("batting"))
                    and isinstance(record.get("bowling"),dict) and bool(record.get("bowling")))
                # Statsguru innings logs do not carry complete independently verified scorecard provenance.
                # Keep them in a diagnostic field; only provenance-complete records feed the report ledger.
                player["espncricinfo_statsguru_innings_diagnostics"]=ordered
                verified_records=[record for record in ordered
                    if is_complete_history_provenance(record)
                    and str(record.get("opponent") or "").strip()
                    and isinstance(record.get("batting"),dict) and bool(record.get("batting"))
                    and isinstance(record.get("bowling"),dict) and bool(record.get("bowling"))]
                player["recent_matches"]=verified_records
                player["history_required_records"]=10
                player["history_verified_records"]=verified_count
                player["history_status"]=("complete_last_10" if verified_count==10 else
                                          "partial_verified_history" if verified_count else
                                          "no_verified_records_in_checked_sources")
                player["history_checked_at"]=datetime.now(timezone.utc).isoformat()
                checked_sources=list(player.get("history_sources_checked") or [])
                label="ESPNcricinfo Statsguru direct T20 innings logs"
                if label not in checked_sources:
                    checked_sources.append(label)
                player["history_sources_checked"]=checked_sources
                player["history_source"]="ESPNcricinfo Statsguru direct T20 innings logs + existing verified sources"
                player["history_coverage_note"]=f"{verified_count}/10 sourced T20 records after ESPNcricinfo supplementation."
                successes+=1
                print(f"Direct Statsguru: {name} ({pid}) supplied {len(rows)} rows; retained {verified_count}/10 verified T20 records.")
            except Exception as exc:
                player_name=str(player.get("name") or "")
                raw_reason=str(exc)
                status_match=re.search(r"HTTP\s+(401|403|429|503)\b",raw_reason,re.I)
                if status_match:
                    status=int(status_match.group(1))
                    label={401:"unauthorized",403:"provider access blocked",429:"rate limited",503:"provider unavailable"}[status]
                    failures[player_name]=f"ESPN Statsguru {label} (HTTP {status}); {raw_reason[:240]}"
                else:
                    failures[player_name]=raw_reason[:400]
                print(f"Direct Statsguru unavailable for {player_name}: {failures[player_name]}",file=sys.stderr)
    # Full replacement clears this collector's stale failures on success;
    # the aggregate is derived from independently owned collector maps.
    data[STATSGURU_FAILURES_KEY]=failures
    data["espncricinfo_direct_failures"]=build_espn_failure_view(data)
    data["espncricinfo_direct_success_count"]=successes
    data["espncricinfo_direct_checked_at"]=datetime.now(timezone.utc).isoformat()
    data["espncricinfo_direct_version"]=14
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Direct Statsguru completed for {successes}/{len(players)} incomplete players.")

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("Direct Statsguru fallback failed safely: "+str(exc),file=sys.stderr)
        sys.exit(1)
