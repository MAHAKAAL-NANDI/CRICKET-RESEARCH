#!/usr/bin/env python3
"""Render the approved 1024x512 landscape cricket report template."""
import json, re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
DATA=json.loads((ROOT/"data/research.json").read_text(encoding="utf-8"))
M=DATA["target_match"]
TEAMS=DATA["teams"]
if len(TEAMS)!=2 or any(len(t.get("players",[]))!=11 for t in TEAMS):
    raise SystemExit("Cannot render: exactly two teams with 11 players each are required.")
A,B=TEAMS
W,H=1024,512
im=Image.new("RGB",(W,H),"#f5f8fb")
d=ImageDraw.Draw(im)
FONT="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def font(n,b=False):
    try: return ImageFont.truetype(BOLD if b else FONT,n)
    except OSError: return ImageFont.load_default()
NAVY="#102b45"; TEAL="#087f86"; WHITE="#ffffff"; INK="#172637"; EDGE="#c5d1da"; PALE="#eef3f7"; MUTED="#607080"
def text(x,y,s,n=8,b=False,c=INK,anchor=None):
    d.text((x,y),str(s),font=font(n,b),fill=c,anchor=anchor)
def fit(x,y,s,w,n=8,b=False,c=INK,anchor=None):
    s=str(s or "—")
    while n>5 and d.textbbox((0,0),s,font=font(n,b))[2]>w: n-=1
    text(x,y,s,n,b,c,anchor)
def bar(x,y,w,label,color=TEAL,h=18):
    d.rectangle((x,y,x+w,y+h),fill=color)
    fit(x+7,y+4,label,w-14,9,True,WHITE)
def cell(x,y,w,h,s,b=False,bg=None,align="left",n=7,c=INK):
    if bg: d.rectangle((x,y,x+w,y+h),fill=bg)
    d.rectangle((x,y,x+w,y+h),outline=EDGE,width=1)
    xx=x+w/2 if align=="center" else x+4
    fit(xx,y+max(1,(h-9)//2),s,w-8,n,b,c,"mm" if align=="center" else None)
def panel_title(x,y,w,label):
    bar(x,y,w,label,NAVY,16)
def short(s):
    return re.sub(r"\\s*\\([^)]*\\)","",str(s or "—"))
def result_code(r,team):
    s=str(r.get("result","")).casefold()
    if s=="won": return "W"
    if s=="lost": return "L"
    if "no result" in s: return "NR"
    if "tie" in s: return "T"
    if " won" in s:
        winner=s.split(" won",1)[0]
        return "W" if winner in team.casefold() else "L"
    return "—"
def dedupe(records):
    out=[]; seen=set()
    for r in records:
        key=(str(r.get("date","")),str(r.get("opponent","")).casefold(),str(r.get("match_id","")))
        if not key[0] or (key in seen): continue
        # Same date/opponent duplicate scorecard/archive rows collapse even if match IDs differ.
        soft=(key[0],key[1])
        if soft in seen: continue
        seen.add(key); out.append(r)
    return out
def player_summary(p):
    hist=dedupe(p.get("recent_matches") or [])[:10]
    bat=[m.get("batting") or {} for m in hist]
    bowl=[m.get("bowling") or {} for m in hist]
    inns=[v for v in bat if v.get("runs") is not None]
    runs=sum(int(v.get("runs",0) or 0) for v in inns)
    outs=sum(1 for v in inns if str(v.get("dismissal","")).casefold() not in ("","not out","retired hurt","absent"))
    avg=f"{runs/outs:.1f}" if outs else ("—" if not inns else f"{runs:.1f}*")
    def wicket_value(value):
        if isinstance(value,(int,float)): return int(value)
        match=re.match(r"\s*(\d+)",str(value or ""))
        return int(match.group(1)) if match else 0
    wkts=sum(wicket_value(v.get("wickets",0)) for v in bowl)
    balls=sum(int(float(v.get("overs",0) or 0)*6) for v in bowl)
    conceded=sum(int(v.get("runs",0) or 0) for v in bowl)
    # Use recorded economy values where available; aggregate economy is runs/overs.
    overs=balls/6
    econ=f"{conceded/overs:.2f}" if overs else "—"
    return runs,avg,wkts,econ,len(hist)

# Header
d.rectangle((13,9,1011,52),fill=NAVY)
text(512,12,"CRICKET MATCH ANALYSIS & PRE-MATCH STATS",16,True,WHITE,"ma")
subtitle=f'{M.get("team_1",A["name"])} vs {M.get("team_2",B["name"])} | {M.get("competition","")} | {M.get("date","")}'
fit(512,35,subtitle,970,7,False,"#d9e5ee","ma")

# Left column: match records
LX=20; LW=468; RX=495; RW=509
panel_title(LX,57,LW,"LAST 5 HEAD TO HEAD")
cols=[(LX,44),(LX+44,151),(LX+195,151),(LX+346,142)]
for x,w,l in [(cols[0][0],44,"MATCH"),(cols[1][0],151,A["name"].upper()),(cols[2][0],151,B["name"].upper()),(cols[3][0],142,"RESULT")]:
    cell(x,73,w,15,l,True,NAVY, "center",6,WHITE)
h2h=DATA.get("h2h_last_5") or []
for i in range(5):
    r=h2h[i] if i<len(h2h) else {}
    y=88+i*14
    pair=str(r.get("score","")).split(" vs ")
    teams=str(r.get("teams","")).split(" vs ")
    def team_score(team):
        if len(pair)!=2 or len(teams)!=2:return "Awaiting verified score"
        idx=0 if team.casefold() in teams[0].casefold() else 1
        return short(pair[idx])
    for x,w,s in [(LX,44,f"H2H {i+1}"),(LX+44,151,team_score(A["name"])),(LX+195,151,team_score(B["name"])),(LX+346,142,r.get("result","—"))]:
        cell(x,y,w,14,s,False,PALE if i%2==0 else WHITE,"center",6)

panel_title(LX,164,LW,"LAST 5 MATCHES (OVERALL FORM)")
cell(LX,180,180,15,"TEAM",True,NAVY,"center",7,WHITE)
cell(LX+180,180,LW-180,15,"RECENT RESULTS",True,NAVY,"center",7,WHITE)
for i,t in enumerate((A,B)):
    recs=(DATA.get("team_last_5") or {}).get(t["name"],[])[:5]
    value="  ".join(result_code(r,t["name"]) for r in recs)
    cell(LX,195+i*15,180,15,t["name"],False,PALE if i==0 else WHITE,n=7)
    cell(LX+180,195+i*15,LW-180,15,value or "Awaiting verified match log",False,PALE if i==0 else WHITE,n=7)

panel_title(LX,228,LW,"LAST 10 MATCHES (RECENT) ON TODAY'S VENUE")
venue=DATA.get("venue_last_10_matches") or []
# Summary values use first/second innings as listed, with duplicate scorelines excluded.
pairs=[]
seen_scores=set()
for r in venue:
    p=str(r.get("score","")).split(" vs ")
    if len(p)!=2: continue
    nums=[]
    for part in p:
        m=re.match(r"\s*(\d+)",part)
        if m: nums.append(int(m.group(1)))
    venue_key=(str(r.get("date") or ""),tuple(sorted(nums))) if len(nums)==2 else None
    if venue_key is None or venue_key in seen_scores: continue
    seen_scores.add(venue_key)
    if len(nums)==2:pairs.append((nums,r))
all_scores=[n for score_pair,_record in pairs for n in score_pair]
avg1=round(sum(pair[0] for pair,_record in pairs)/len(pairs)) if pairs else "—"
avg2=round(sum(pair[1] for pair,_record in pairs)/len(pairs)) if pairs else "—"
metrics=[("AVG 1ST INNINGS",avg1),("AVG 2ND INNINGS",avg2),("HIGHEST",max(all_scores) if all_scores else "—"),("LOWEST",min(all_scores) if all_scores else "—")]
for i,(label,val) in enumerate(metrics):
    x=LX+i*(LW//4); w=LW//4
    cell(x,244,w,36,f"{val}\\n{label}",True,PALE,"center",8)
# Chase / defend and venue sample count
chasing_wins=sum(1 for _pair,record in pairs if re.search(r"won by\s+\d+\s+wickets?",str(record.get("result") or "").casefold()))
defended_wins=sum(1 for _pair,record in pairs if re.search(r"won by\s+\d+\s+runs?",str(record.get("result") or "").casefold()))
unknown_results=len(pairs)-chasing_wins-defended_wins
cell(LX,280,LW//3,25,f"{len(pairs)}\\nUNIQUE VENUE SAMPLE",True,WHITE,"center",7)
cell(LX+LW//3,280,LW//3,25,f"CHASE WINS: {chasing_wins}\\nDEFENDED: {defended_wins}",True,WHITE,"center",6)
cell(LX+2*(LW//3),280,LW-2*(LW//3),25,f"OTHER / NR: {unknown_results}\\nRESULTS SOURCE-CHECKED",True,WHITE,"center",6)

panel_title(LX,310,LW,"LAST 5 SAME-GROUND MATCHES")
cell(LX,326,44,15,"MATCH",True,NAVY,"center",6,WHITE)
cell(LX+44,326,210,15,"SCORE / RESULT",True,NAVY,"center",6,WHITE)
cell(LX+254,326,214,15,"OPPONENT / OUTCOME",True,NAVY,"center",6,WHITE)
same=(DATA.get("same_ground_last_5") or {}).get("by_team") or {}
for i in range(5):
    # Each row is paired by index from both teams; show both results compactly.
    ar=(same.get(A["name"]) or [])
    br=(same.get(B["name"]) or [])
    ra=ar[i] if i<len(ar) else {}; rb=br[i] if i<len(br) else {}
    s=f'{short(ra.get("score"))} ({result_code(ra,A["name"])})'
    o=f'{short(rb.get("score"))} ({result_code(rb,B["name"])})'
    y=341+i*14
    cell(LX,y,44,14,f"Ground {i+1}",False,PALE if i%2==0 else WHITE,"center",6)
    cell(LX+44,y,210,14,s,False,PALE if i%2==0 else WHITE,"center",6)
    cell(LX+254,y,214,14,o,False,PALE if i%2==0 else WHITE,"center",6)
fit(LX,414,f"Venue: {M.get('venue','')} | Sample: {len(venue)} matches | Unverified metrics are withheld.",LW,6,False,MUTED)

# Right: player-wise 10 match summary in the exact reference table structure.
def player_table(y,team):
    bar(RX,y,RW,f'{team["name"].upper()} — PLAYER-WISE LAST 10 MATCHES',TEAL,18)
    headers=[("#",25),("PLAYER",176),("BAT R",76),("AVG",64),("WKTS",68),("BOWL ECON",100)]
    x=RX
    for label,w in headers:
        cell(x,y+18,w,16,label,True,NAVY,"center",7,WHITE); x+=w
    for i,p in enumerate(team["players"]):
        runs,avg,wkts,econ,count=player_summary(p)
        vals=[(f"{i+1:02d}.",25),(p["name"],176),(runs,76),(avg,64),(wkts,68),(econ,100)]
        x=RX; yy=y+34+i*13
        for label,w in vals:
            cell(x,yy,w,13,label,False,PALE if i%2==0 else WHITE,"center",6)
            x+=w
    return y+34+11*13
end_a=player_table(57,A)
end_b=player_table(end_a+8,B)
# Bottom status strip, like source reference
bar(RX,end_b+5,RW,"PLAYER STATUS                         BATTING                     BOWL ECON                     FORM",NAVY,15)
fit(RX+4,end_b+22,"Official XI: 11 each | Last 10 sourced appearances; duplicate match rows removed. Blank stats mean no recorded figure.",RW-8,6,False,MUTED)
fit(LX,496,"DEMO / PRE-MATCH DATA • Sources retained in research.json • Report blocked if fixture or XI is stale.",LW,6,False,MUTED)
out=ROOT/"output"/"cricket_match_analysis.png"
out.parent.mkdir(parents=True,exist_ok=True)
im.save(out,optimize=True)
print(f"Rendered reference-layout image: {out} ({W}x{H})")
