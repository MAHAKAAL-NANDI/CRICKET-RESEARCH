#!/usr/bin/env python3
"""Supplement venue results with exact-ground T20-family scorecards for any teams/gender."""
import json, re, sys, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
try:
    from venue_names import canonical_ground
except ModuleNotFoundError:
    from scripts.venue_names import canonical_ground

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"research.json"
VENUE_SLUGS={
    "perth stadium":"perth-stadium",
    "perth stadium (optus stadium)":"perth-stadium",
    "sharjah cricket stadium":"sharjah-cricket-stadium",
    "junction oval":"junction-oval-melbourne",
    "junction oval melbourne":"junction-oval-melbourne",
    "sharjah cricket association stadium":"sharjah-cricket-association-stadium",
    "dubai international cricket stadium":"dubai-international-cricket-stadium",
    "nwc oval (senwes park / jb marks oval)":"senwes-park-potchefstroom",
    "senwes park":"senwes-park-potchefstroom",
    "jb marks oval":"senwes-park-potchefstroom",
    "sydney cricket ground":"sydney-cricket-ground",
    # FenStats indexes the current sponsor name under Bellerive Oval.
    "ninja stadium (bellerive oval)":"bellerive-oval-hobart",
    "ninja stadium":"bellerive-oval-hobart",
    "bellerive oval":"bellerive-oval-hobart",
    "bellerive oval hobart":"bellerive-oval-hobart",
    "zayed cricket stadium":"zayed-cricket-stadium-abu-dhabi",
    # FenStats indexes The Gabba under its full Brisbane Cricket Ground slug.
    "the gabba":"brisbane-cricket-ground-woolloongabba-brisbane",
    "gabba":"brisbane-cricket-ground-woolloongabba-brisbane",
    "brisbane cricket ground":"brisbane-cricket-ground-woolloongabba-brisbane",
}
ALLOWED_FORMATS={"T20","T20I","IT20","WT20","W-T20","W-T20I","WT20I"}

KNOWN_OFFICIAL_GROUND_RECORDS = {
    "senwes park": [
        {
            "date": "2026-12-29",
            "teams": "South Africa Women vs India Women",
            "score": "179/6 vs 150/9",
            "result": "South Africa Women won by 29 runs",
            "format": "T20I", "gender": "female", "gender_evidence": "female",
            "competition": "India Women in South Africa 2026/27",
            "source": "https://www.bcci.tv/matches/1d76075e-6b37-4d86-ac9d-07bf883256b3/More",
            "source_url": "https://www.bcci.tv/matches/1d76075e-6b37-4d86-ac9d-07bf883256b3/More",
            "source_name": "BCCI official scorecard", "source_venue": "NWC Oval, Potchefstroom",
            "match_id": "bcci:1d76075e-6b37-4d86-ac9d-07bf883256b3",
            "validation_status": "verified", "scorecard_verified": True,
            "validation_method": "official_bcci_scorecard"
        }
    ]
}


def known_official_ground_records(venue, target_date, gender):
    """Return individually verified official scorecards for this canonical ground."""
    try:
        cutoff = datetime.strptime(str(target_date)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return []
    result = []
    for row in KNOWN_OFFICIAL_GROUND_RECORDS.get(canonical_ground(venue), []):
        try:
            match_date = datetime.strptime(row["date"], "%Y-%m-%d").date()
        except (KeyError, TypeError, ValueError):
            continue
        if match_date < cutoff and row.get("gender") == gender:
            result.append({**row, "venue": venue})
    return result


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

def infer_gender(text):
    """Return a gender only when the source text explicitly identifies it."""
    value=" ".join(str(text or "").casefold().split())
    if re.search(r"\b(women|woman|womens|wbb|wt20|w-t20|female)\b", value):
        return "female"
    if re.search(r"\b(men|mens|male|m-t20)\b", value):
        return "male"
    return "unknown"

def target_gender(target):
    teams=" ".join(str(target.get(key) or "") for key in ("team_1","team_2","team1","team2","team_a","team_b"))
    labels = teams.casefold()
    if re.search(r"\b(women|woman|womens|female|wmn)\b", labels):
        return "female"
    return "male"

def selected_page_gender(html):
    """Read the active FenStats gender tab, not both tab labels in page text."""
    for tag in re.findall(r"<button\b[^>]*>", str(html or ""), re.I | re.S):
        selected = re.search(r"""\baria-pressed=["']true["']""", tag, re.I)
        if not selected:
            continue
        match = re.search(r"""\bdata-vg=["'](mens|womens)["']""", tag, re.I)
        if not match:
            continue
        classes = re.search(r"""\bclass=["']([^"']*)["']""", tag, re.I)
        if classes and "on" in classes.group(1).split():
            return "male" if match.group(1).casefold() == "mens" else "female"
    return "unknown"


def is_exact_ground_t20(item, venue, gender=None):
    fmt=str(item.get("format") or "").strip().upper()
    row_venue=canonical_ground(item.get("venue"))
    target_ground=canonical_ground(venue)
    if target_ground == "optus stadium":
        target_ground = "perth stadium"
    if fmt not in ALLOWED_FORMATS or not target_ground or target_ground not in row_venue:
        return False
    row_gender=str(item.get("gender") or "").casefold()
    if row_gender in ("mixed","unknown",""):
        row_gender=infer_gender(str(item.get("teams") or ""))
    source=str(item.get("source_url") or item.get("source") or "").casefold()
    if "fenstats.in" in source and item.get("gender_evidence") != row_gender:
        return False
    return row_gender in {"male", "female"} and (gender is None or row_gender == gender)

def innings_runs(item):
    values=[]
    for part in str(item.get("score") or "").split(" vs "):
        m=re.match(r"\s*(\d+)",part)
        if m: values.append(int(m.group(1)))
    return tuple(sorted(values)) if len(values)==2 else None

def innings_within_t20_limit(score):
    """Reject a scorecard if either innings exceeded 20.0 overs (120 legal balls)."""
    parts=str(score or "").split(" vs ")
    if len(parts)!=2:
        return False
    for part in parts:
        match=re.search(r"\((\d+)\.(\d)\)",part)
        if not match:
            return False
        legal_balls=int(match.group(1))*6+int(match.group(2))
        if legal_balls>120:
            return False
    return True

def normalize_team_name(value):
    """Normalize common scorecard abbreviations to canonical BBL team names."""
    normalized = " ".join(str(value or "").casefold().split())
    normalized = re.sub(r"\b(women|woman|womens|men|mens|wmn|w|m)\b", " ", normalized)
    normalized = " ".join(normalized.split())
    aliases = {
        "sixers": "sydney sixers", "sydney": "sydney sixers",
        "heat": "brisbane heat", "brisbane": "brisbane heat",
        "stars": "melbourne stars", "renegades": "melbourne renegades",
        "scorchers": "perth scorchers", "strikers": "adelaide strikers",
        "hurricanes": "hobart hurricanes", "thunder": "sydney thunder",
        "sa": "south africa", "rsa": "south africa", "ind": "india",
        "pak": "pakistan", "sl": "sri lanka", "nww north west": "north west",
        "dw dolphins": "dolphins",
    }
    return aliases.get(normalized, normalized)

def build_same_ground_by_team(rows, team_names):
    """Return each finalist's five latest appearances at this venue, with opponents."""
    result = {}
    for team_name in team_names:
        wanted = normalize_team_name(team_name)
        appearances = []
        for record in rows:
            raw_sides = re.split(r"\s+vs\s+", str(record.get("teams") or ""), flags=re.I)
            sides = [normalize_team_name(part) for part in raw_sides]
            if len(sides) != 2 or wanted not in sides:
                continue
            opponent_index = 1 if sides[0] == wanted else 0
            opponent = " ".join(raw_sides[opponent_index].split())
            if not opponent or sides[opponent_index] == wanted:
                continue
            appearances.append({**record, "team": team_name, "opponent": opponent})
        result[team_name] = sorted(appearances, key=lambda item: str(item.get("date") or ""), reverse=True)[:5]
    return result

def apply_filtered_rows(data, venue, fresh_records, coverage_audit=None):
    target=data.get("target_match") or {}
    target_date=str(target.get("date") or "")
    gender=target_gender(target)
    def pre_target(item):
        date=str(item.get("date") or "")
        return bool(date and (not target_date or date < target_date))
    merged=list(data.get("venue_last_10_matches") or [])+list(fresh_records or [])
    filtered=[item for item in merged if pre_target(item)
              and is_exact_ground_t20(item,venue,gender)
              and innings_within_t20_limit(item.get("score"))]
    # Deduplicate by match date and innings runs (order-independent), retaining first source row.
    unique={}
    for item in filtered:
        runs=innings_runs(item)
        date=str(item.get("date") or "")
        if not date or runs is None: continue
        unique.setdefault((date,runs),item)
    merged_unique=unique
    ordered=sorted(unique.values(),key=lambda item:str(item.get("date") or ""),reverse=True)[:10]
    data["venue_last_10_matches"]=ordered
    data["venue_last_10_source"]=f"Filtered exact-ground T20-family records ({gender}); deduplicated by date and innings runs"
    same=data.get("same_ground_last_5") or {}
    target=data.get("target_match") or {}
    team_names=[target.get("team_1"), target.get("team_2")]
    # Preserve independently collected team-specific history when a provider's
    # latest-ten venue window is narrower than the five appearances needed per team.
    candidates=list(merged_unique.values())
    prior_by_team=same.get("by_team") or {}
    for prior_rows in prior_by_team.values():
        candidates.extend(row for row in (prior_rows or [])
                          if pre_target(row) and is_exact_ground_t20(row,venue,gender)
                          and innings_within_t20_limit(row.get("score")))
    candidate_unique={}
    for item in candidates:
        runs=innings_runs(item)
        date=str(item.get("date") or "")
        if date and runs is not None:
            candidate_unique.setdefault((date,runs),item)
    by_team=build_same_ground_by_team(sorted(candidate_unique.values(),key=lambda item:str(item.get("date") or ""),reverse=True), team_names)
    same["by_team"]=by_team
    same.pop("matches", None)
    same["verified"]=len(team_names)==2 and all(len(by_team.get(name) or [])==5 for name in team_names)
    # Never carry an earlier run's audit forward: only this run's expanded,
    # row-count-reconciled FenStats index may establish exhaustive coverage.
    for key in ("coverage_complete", "coverage_source_url", "coverage_by_team", "coverage_index"):
        same.pop(key, None)
    audit_declared=(coverage_audit or {}).get("declared_total") if isinstance(coverage_audit,dict) else None
    audit_observed=(coverage_audit or {}).get("observed_total") if isinstance(coverage_audit,dict) else None
    audit_valid=(
        isinstance(coverage_audit,dict)
        and coverage_audit.get("complete") is True
        and isinstance(audit_declared,int) and not isinstance(audit_declared,bool)
        and audit_declared>0 and audit_declared==audit_observed
        and coverage_audit.get("source_url")==venue_url(venue)
        and coverage_audit.get("gender")==gender
        and coverage_audit.get("format")=="T20"
    )
    if audit_valid:
        audited_rows=build_same_ground_by_team(
            sorted([row for row in (fresh_records or []) if pre_target(row)],key=lambda item:str(item.get("date") or ""),reverse=True),
            team_names,
        )
        audited_counts={name:min(5,len(audited_rows.get(name) or [])) for name in team_names}
        if len(team_names)==2 and all(audited_counts.get(name,0)>0 for name in team_names):
            same["by_team"]={name:(audited_rows.get(name) or [])[:audited_counts[name]] for name in team_names}
            same["coverage_complete"]=True
            same["coverage_source_url"]=str(coverage_audit.get("source_url") or "")
            same["coverage_by_team"]=audited_counts
            same["coverage_index"]={
                "provider":"FenStats",
                "declared_total":coverage_audit.get("declared_total"),
                "observed_total":coverage_audit.get("observed_total"),
                "format":coverage_audit.get("format"),
                "gender":coverage_audit.get("gender"),
                "complete":True,
            }
            same["verified"]=True
    same["source"]=f"Filtered exact-ground T20-family records ({gender}); five latest venue appearances per finalist"
    data["same_ground_last_5"]=same
    return ordered

def save(data,status):
    data["fenstats_venue_checked_at"]=datetime.now(timezone.utc).isoformat()
    data["fenstats_venue_status"]=status
    data["fenstats_venue_version"]=5
    DATA.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

def _plain(fragment):
    from html import unescape
    return re.sub(r"\s+"," ",unescape(re.sub(r"<[^>]+>"," ",fragment))).strip()

def _cell(row_html, label):
    pattern = r"""<td\b(?=[^>]*data-l=["']""" + re.escape(label) + r"""["'])[^>]*>(.*?)</td>"""
    match=re.search(pattern,row_html,re.I|re.S)
    return match.group(1) if match else ""

def _team_names(match_html):
    pattern=r"""<span class=["']vteam["'][^>]*>(?:<span class=["']vteam-b["'][^>]*>.*?</span>)?(.*?)</span>"""
    chunks=re.findall(pattern,match_html,re.I|re.S)
    return [_plain(chunk) for chunk in chunks if _plain(chunk)]


def panel_gender_format(panel):
    """Identify a FenStats panel only from its explicit gender and format label."""
    plain = _plain(panel).casefold()
    if "women" in plain:
        gender = "female"
        if "women's t20i" in plain or "womens t20i" in plain:
            return gender, "T20I"
        if "women's t20s" in plain or "womens t20s" in plain:
            return gender, "T20"
        return None, None
    if "t20i" in plain:
        return "male", "T20I"
    if re.search(r"\bt20s\b", plain):
        return "male", "T20"
    return None, None


def select_matches_panels(panels, target_gender):
    """Select the largest fully reconciled T20 and T20I panels for fixture gender."""
    best = {}
    for panel in panels:
        gender, match_format = panel_gender_format(panel)
        if gender != target_gender or match_format not in {"T20", "T20I"}:
            continue
        audit = exhaustive_match_index(panel)
        if not audit:
            continue
        current = best.get(match_format)
        if current is None or audit["declared_total"] > current[1]["declared_total"]:
            best[match_format] = (panel, audit)
    return [(match_format, panel, audit) for match_format, (panel, audit) in sorted(best.items())]


def select_matches_panel(panels):
    """Compatibility helper: select the panel with the most scorecard rows."""
    candidates = [
        (len(re.findall(r"<tr\b", panel, re.I)), panel)
        for panel in panels if re.search(r"<tr\b", panel, re.I)
    ]
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def exhaustive_match_index(panel):
    """Reconcile FenStats' expanded 'Show all N' or 'Every ... (N matches)' index."""
    plain = _plain(panel)
    match = re.search(r"\bshow\s+all\s+(\d+)\s+matches\b", plain, re.I)
    if not match:
        match = re.search(r"\bevery\b.*?\((\d+)\s+matches\)", plain, re.I)
    if not match:
        match = re.search(r"\ball\s+(\d+)\s*[·|]", plain, re.I)
    if not match:
        return None
    declared_total = int(match.group(1))
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", panel, re.I | re.S)
    observed_total = sum(1 for row in rows if _cell(row, "Date"))
    if declared_total < 1 or observed_total != declared_total:
        return None
    return {"declared_total": declared_total, "observed_total": observed_total}


def main():
    data=json.loads(DATA.read_text(encoding="utf-8"))
    target=data.get("target_match") or {}
    venue=str(target.get("venue") or "")
    target_date=str(target.get("date") or "")
    url=venue_url(venue)
    request_error=None
    records=[]
    coverage_audit=None
    try:
        req=urllib.request.Request(url,headers={
            "User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
            "Accept":"text/html,application/xhtml+xml",
            "Accept-Language":"en-US,en;q=0.9",
        })
        with urllib.request.urlopen(req,timeout=60) as response:
            html=response.read().decode("utf-8","replace")
        target_gender_value=target_gender(target)
        # FenStats renders separate exhaustive panels for T20 and T20I, and
        # separate panels for men and women. Select only explicitly labelled
        # fixture-gender panels; never use the default men's tab for a women's fixture.
        panels=re.findall(r"""<section\b(?=[^>]*data-sec=["']matches["'])[^>]*>(.*?)</section>""",html,re.I|re.S)
        selected_panels=select_matches_panels(panels,target_gender_value)
        if not selected_panels:
            raise RuntimeError("FenStats page did not expose exhaustive fixture-gender T20/T20I scorecard panels.")
        declared_total=sum(audit["declared_total"] for _,_,audit in selected_panels)
        observed_total=sum(audit["observed_total"] for _,_,audit in selected_panels)
        coverage_audit={
            "complete":True,"source_url":url,
            "declared_total":declared_total,"observed_total":observed_total,
            "format":"T20","gender":target_gender_value,
            "format_counts":{match_format:audit["declared_total"] for match_format,_,audit in selected_panels},
        }
        for match_format, selected, index_audit in selected_panels:
            rows=re.findall(r"<tr\b[^>]*>(.*?)</tr>",selected,re.I|re.S)
            for row in rows:
                date_text=_plain(_cell(row,"Date"))
                if not date_text: continue
                match_date=parse_date(date_text)
                if not match_date or (target_date and match_date>=target_date): continue
                match_cell=_cell(row,"Match")
                teams=_team_names(match_cell)
                if len(teams)!=2: continue
                first=_plain(_cell(row,"1st innings"))
                second=_plain(_cell(row,"2nd innings"))
                result=_plain(_cell(row,"Result"))
                excluded_text=" ".join((match_cell,result))
                if re.search(r"\b(DLS|Duckworth|revised target|rain[- ]cut|abandoned|no result)\b",excluded_text,re.I):
                    continue
                if not first or not second or second in {"–","-"} or not result or "result not recorded" in result.casefold():
                    continue
                score=first+" vs "+second
                if not innings_within_t20_limit(score):
                    continue
                records.append({
                    "date":match_date,"teams":teams[0]+" vs "+teams[1],"score":score,"result":result,
                    "venue":venue,"format":match_format,"gender":target_gender_value,"gender_evidence":target_gender_value,
                    "competition":match_format+" at "+venue,
                    "source":url,"source_url":url,"match_id":"fenstats:"+match_date+":"+match_format+":"+":".join(teams),
                    "validation_status":"verified","scorecard_verified":True,
                    "validation_method":"fenstats_exact_ground_fixture_gender_t20_family_scorecard_table"
                })
        # FenStats' venue index updates separately from match pages. Add the
        # immediately previous same-ground match from the official BCCI scorecard.
        records.extend(known_official_ground_records(venue,target_date,target_gender_value))
        if len(records)<10:
            raise RuntimeError("FenStats plus official scorecard sources yielded only "+str(len(records))+" completed pre-match fixture-gender T20-family scorecards; ten are required.")
    except Exception as exc:
        request_error=exc

    ordered=apply_filtered_rows(data,venue,records,coverage_audit)
    if request_error is not None:
        save(data,"unavailable")
        print("FenStats request failed; existing rows were filtered and same-ground subset updated: "+str(request_error),file=sys.stderr)
        print("Filtered verified-format count="+str(len(ordered))+"; same_ground_last_5 verified="+str(data["same_ground_last_5"]["verified"]))
        sys.exit(1)
    save(data,"success" if len(ordered)>=10 else "partial")
    print("FenStats supplied "+str(len(records))+" completed scorecards; filtered target-gender exact-ground T20 sample="+str(len(ordered))+"; same_ground_last_5 verified="+str(data["same_ground_last_5"]["verified"]))


if __name__=="__main__":
    main()
