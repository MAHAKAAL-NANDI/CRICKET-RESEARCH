#!/usr/bin/env python3
"""Supplement current Cricbuzz ground results with FenStats historical T20 scorecards."""
import json, re, sys, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
VENUE_SLUGS={
    "sharjah cricket stadium":"sharjah-cricket-stadium",
    "sharjah cricket association stadium":"sharjah-cricket-association-stadium",
    "dubai international cricket stadium":"dubai-international-cricket-stadium",
    "zayed cricket stadium":"zayed-cricket-stadium-abu-dhabi",
}

class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth=0; self.tables=[]; self.table=None; self.row=None; self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=="table":
            self.depth+=1
            if self.depth==1: self.table=[]
        elif self.depth==1 and tag=="tr":
            self.row=[]
        elif self.depth==1 and tag in ("td","th"):
            self.cell=[]
    def handle_data(self,data):
        if self.depth==1 and self.cell is not None: self.cell.append(data)
    def handle_endtag(self,tag):
        if self.depth==1 and tag in ("td","th") and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split())); self.cell=None
        elif self.depth==1 and tag=="tr" and self.row is not None:
            if self.row: self.table.append(self.row)
            self.row=None
        elif tag=="table" and self.depth:
            self.depth-=1
            if self.depth==0 and self.table is not None:
                self.tables.append(self.table); self.table=None

def venue_url(venue):
    base=str(venue or "").split(",")[0].strip()
    slug=VENUE_SLUGS.get(base.casefold())
    if not slug: slug=re.sub(r"[^a-z0-9]+","-",base.casefold()).strip("-")
    return "https://fenstats.in/venue/"+slug

def parse_date(value):
    for fmt in ("%d %b %Y","%d %B %Y"):
        try: return datetime.strptime(value.strip(),fmt).date().isoformat()
        except ValueError: pass
    return ""

def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target=data.get("target_match") or {}
    venue=str(target.get("venue") or "")
    url=venue_url(venue)
    req=urllib.request.Request(url,headers={
        "User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept":"text/html,application/xhtml+xml",
        "Accept-Language":"en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req,timeout=60) as response:
        html=response.read().decode("utf-8","replace")
    parser=Tables(); parser.feed(html)
    target_date=str(target.get("date") or "")
    records=[]
    for table in parser.tables:
        if not table: continue
        header=[re.sub(r"[^a-z0-9]+"," ",x.casefold()).strip() for x in table[0]]
        if not (any("date"==x for x in header) and any("match"==x for x in header)
                and any("1st innings" in x for x in header) and any("2nd innings" in x for x in header)
                and any("result"==x for x in header)):
            continue
        positions={name:next(i for i,x in enumerate(header) if name in x) for name in ("date","match","1st innings","2nd innings","result")}
        for row in table[1:]:
            if max(positions.values())>=len(row): continue
            date=parse_date(row[positions["date"]])
            if not date or (target_date and date>=target_date): continue
            teams=row[positions["match"]]
            first=row[positions["1st innings"]]
            second=row[positions["2nd innings"]]
            result=row[positions["result"]]
            if not teams or not first or not second or not result: continue
            records.append({"date":date,"teams":teams,"score":first+" vs "+second,"result":result,
                "venue":venue,"format":"T20","competition":"T20 matches at venue",
                "source":url,"match_id":"fenstats:"+date+":"+teams})
        # The venue page has separate T20I/ODI/Test tables with the same
        # columns. The first matching table is the explicitly labelled T20s table.
        break
    if not records:
        raise RuntimeError("FenStats venue page did not expose a parseable recent T20 scorecard table.")
    old=data.get("venue_last_10_matches") or []
    # Merge sources, then collapse duplicate scorecards even when team labels,
    # innings order, or provider match IDs differ. Prefer Cricbuzz/Cricsheet
    # scorecards over FenStats when the underlying match is the same.
    merged=list(old)+records
    def score_signature(item):
        nums=[]
        for part in str(item.get("score") or "").split(" vs "):
            match=re.match(r"\s*(\d+)",part)
            if match: nums.append(int(match.group(1)))
        if len(nums)!=2: return None
        return tuple(sorted(nums))
    def duplicate_key(item):
        signature=score_signature(item)
        date=str(item.get("date") or "")
        if not date or signature is None: return None
        return (date,signature)
    def source_rank(item):
        src=str(item.get("source") or "").casefold()
        return 0 if "cricbuzz" in src or "cricsheet" in src else 1
    unique={}
    for item in sorted(merged,key=source_rank):
        key=duplicate_key(item)
        if key is None:
            # Invalid score rows are not eligible to fill the verified sample.
            continue
        unique.setdefault(key,item)
    ordered=sorted(unique.values(),key=lambda x:x.get("date") or "",reverse=True)
    if len(ordered)>=10:
        data["venue_last_10_matches"]=ordered[:10]
        data["venue_last_10_source"]="Cricbuzz/Cricsheet + FenStats exact-ground T20 scorecards; duplicate fixtures collapsed"
    targets=[str(target.get("team_1") or ""),str(target.get("team_2") or "")]
    def norm_team(value):
        value=re.sub(r"\s+(men|women)$","",str(value or "").strip(),flags=re.I)
        normalized=" ".join(re.sub(r"[^a-z0-9]+"," ",value.casefold()).split())
        return {"adkr":"abu dhabi knight riders","gg":"gulf giants"}.get(normalized,normalized)
    by_team={team:[] for team in targets}
    for row in ordered:
        sides=[part.strip() for part in str(row.get("teams") or "").split(" vs ")]
        scores=[part.strip() for part in str(row.get("score") or "").split(" vs ")]
        if len(sides)!=2 or len(scores)!=2:
            continue
        for team in targets:
            index=next((i for i,side in enumerate(sides) if norm_team(side)==norm_team(team)),None)
            if index is None or len(by_team[team])>=5:
                continue
            opponent=sides[1-index]
            result=str(row.get("result") or "")
            result_label="Won" if norm_team(result.split(" won",1)[0])==norm_team(team) else ("Lost" if " won" in result.casefold() else result)
            by_team[team].append({
                "date":row["date"],"opponent":opponent,"score":scores[index],
                "opponent_score":scores[1-index],"result":result_label,
                "source":row.get("source") or url,"match_id":row.get("match_id") or ("fenstats:"+row["date"]+":"+row["teams"]),
            })
    same_matches=ordered[:5]
    if len(same_matches)>=5:
        data["same_ground_last_5"]={
            "verified":True,"source":url,"matches":same_matches,
            "by_team":by_team,"by_team_checked":True,
            "by_team_match_counts":{team:len(rows) for team,rows in by_team.items()},
        }
    data["fenstats_venue_checked_at"]=datetime.now(timezone.utc).isoformat()
    data["fenstats_venue_status"]="success" if len(ordered)>=10 else "partial"
    data["fenstats_venue_version"]=3
    print(f"FenStats supplied {len(records)} historical T20 scorecards; merged exact-ground sample={len(ordered)}; saved={len(ordered)>=10}.")
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

if __name__=="__main__":
    try: main()
    except Exception as exc:
        print("FenStats venue fallback unavailable; retaining existing sourced ground rows: "+str(exc),file=sys.stderr)
        try:
            data=json.loads(DATA.read_text(encoding="utf-8"))
            data["fenstats_venue_checked_at"]=datetime.now(timezone.utc).isoformat()
            data["fenstats_venue_status"]="unavailable"
            data["fenstats_venue_version"]=3
            DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        except Exception:
            pass
        sys.exit(1)
