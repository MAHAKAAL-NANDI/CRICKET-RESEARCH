#!/usr/bin/env python3
"""Render the approved 4:3 two-column CRICKET MATCH ANALYSIS & PRE-MATCH STATS image."""
import json, re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
DATA=json.loads((ROOT/"data/research.json").read_text(encoding="utf-8"))
M=DATA["target_match"]
TEAMS=DATA["teams"]
if len(TEAMS)!=2 or any(len(t.get("players",[]))!=11 for t in TEAMS):
    raise SystemExit("Cannot render: exactly two teams with 11 verified players each are required.")
A,B=TEAMS
W,H=1152,864
im=Image.new("RGB",(W,H),"#f4f8fb")
d=ImageDraw.Draw(im)
FONT="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def font(n,b=False):
    try: return ImageFont.truetype(BOLD if b else FONT,n)
    except OSError: return ImageFont.load_default()
NAVY="#102b4e"; BLUE="#287fa7"; TEAL="#0b9e91"; INK="#111c2b"
WHITE="#ffffff"; PALE="#f4f9fc"; EDGE="#aab9c5"; MUTED="#647789"
def txt(x,y,s,n=14,b=False,c=INK,anchor=None):
    d.text((x,y),str(s),font=font(n,b),fill=c,anchor=anchor)
def fit(x,y,s,maxw,n=12,b=False,c=INK):
    s=str(s or "—")
    while n>8 and d.textbbox((0,0),s,font=font(n,b))[2]>maxw: n-=1
    txt(x,y,s,n,b,c)
def panel(x,y,w,h,title,color=NAVY):
    d.rounded_rectangle((x,y,x+w,y+h),radius=10,fill=WHITE,outline=EDGE,width=1)
    d.rounded_rectangle((x+1,y+1,x+w-1,y+34),radius=9,fill=color)
    d.rectangle((x+1,y+23,x+w-1,y+34),fill=color)
    size=17\n    while size>9 and d.textbbox((0,0),title,font=font(size,True))[2]>w-18: size-=1\n    txt(x+w/2,y+7,title,size,True,WHITE,"ma")
def badge(x,y,code):
    color={"W":"#0d9d86","L":"#df5757","D":"#8293a1"}.get(code,"#a0aab2")
    d.rounded_rectangle((x,y,x+18,y+18),radius=4,fill=color)
    txt(x+9,y+1,code,12,True,WHITE,"ma")
def outcome(rec,team):
    result=str(rec.get("result","")).casefold()
    teams=str(rec.get("teams","")).casefold()
    if " won" in result:
        winner=result.split(" won",1)[0].strip()
        if winner and winner in team.casefold(): return "W"
        if winner: return "L"
    if "tie" in result: return "D"
    if "no result" in result: return "—"
    # Team-form records explicitly store Won/Lost for the named team.
    if result=="won": return "W"
    if result=="lost": return "L"
    return "—"
def score_pair(rec):
    return str(rec.get("score") or rec.get("teams") or "—")
def subhead(x,y,w,label,color):
    d.rounded_rectangle((x,y,x+w,y+23),radius=5,fill=color)
    txt(x+w/2,y+3,label,13,True,WHITE,"ma")
def short_score(s):
    return re.sub(r"\s*\(\d+(?:\.\d+)?\)\s*","",str(s or "—"))
# Header — title and fixture subtitle only, matching reference proportions.
d.rounded_rectangle((35,20,1117,108),radius=12,fill="#fbfdff",outline="#d4e0e8",width=1)
txt(576,31,"CRICKET MATCH ANALYSIS & PRE-MATCH STATS",30,True,NAVY,"ma")
subtitle=f'{M.get("team_1",A["name"])} vs {M.get("team_2",B["name"])} • {M.get("competition","")} • {M.get("format","T20")}'
txt(576,72,subtitle,17,False,INK,"ma")
d.rounded_rectangle((37,101,1115,108),radius=3,fill=TEAL)

# Left column: four mandatory match-history panels.
LX,LW=36,522
# 1. Head to head
panel(LX,126,LW,160,"LAST 5 HEAD TO HEAD")
x1,x2=52,309; cw=242
subhead(x1,173,cw,A["name"].upper(),NAVY); subhead(x2,173,cw,B["name"].upper(),BLUE)
h2h=DATA.get("h2h_last_5",[])[:5]
for i in range(5):
    rec=h2h[i] if i<len(h2h) else {}
    yy=200+i*16
    if i%2==0:
        d.rectangle((x1,yy,x1+cw,yy+16),fill=PALE); d.rectangle((x2,yy,x2+cw,yy+16),fill=PALE)
    score=str(rec.get("score","—"))
    # H2H score ordering follows the teams string, so display the corresponding side.
    pair=[z.strip() for z in score.split(" vs ")]
    names=str(rec.get("teams","")).casefold()
    for team,x in ((A["name"],x1),(B["name"],x2)):
        idx=0 if team.casefold() in names.split(" vs ")[0] else 1
        val=pair[idx] if len(pair)>1 else score
        fit(x+5,yy+1,short_score(val),cw-38,11)
        badge(x+cw-25,yy, outcome(rec,team))
# 2. Overall form
panel(LX,296,LW,154,"LAST 5 MATCHES (OVERALL FORM)")
subhead(x1,342,cw,f'{A["name"]} vs OTHER',NAVY); subhead(x2,342,cw,f'{B["name"]} vs OTHER',BLUE)
for team,x in ((A,x1),(B,x2)):
    rows=(DATA.get("team_last_5",{}).get(team["name"],[]) or [])[:5]
    for i in range(5):
        yy=369+i*15
        if i%2==0: d.rectangle((x,yy,x+cw,yy+15),fill=PALE)
        rec=rows[i] if i<len(rows) else {}
        fit(x+5,yy+1,short_score(rec.get("score")),cw-45,10)
        badge(x+cw-24,yy-1,outcome(rec,team["name"]))
# 3. Venue form / stats
panel(LX,460,LW,218,"LAST 10 MATCHES (RECENT) ON TODAY'S MATCH VENUE")
venue=(DATA.get("venue_last_10_matches") or [])[:10]
# Two team columns: score lines are the same verified ground sample; W/L is each team's match result when involved.
for team,x,color in ((A,x1,NAVY),(B,x2,BLUE)):
    subhead(x,506,cw,f'{team["name"][:22]}',color)
    rows=[]
    for rec in venue:
        sides=str(rec.get("teams","")).split(" vs ")
        involved=any(team["name"].casefold() in s.casefold() for s in sides)
        if involved: rows.append(rec)
    for i in range(5):
        yy=533+i*15
        rec=rows[i] if i<len(rows) else {}
        if i%2==0: d.rectangle((x,yy,x+cw,yy+15),fill=PALE)
        fit(x+4,yy+1,short_score(rec.get("score")) if rec else "—",cw-42,10)
        badge(x+cw-24,yy-1,outcome(rec,team["name"]) if rec else "—")
# shared sample-derived venue metrics in footer
def innings_scores(records):
    vals=[]
    for r in records:
        pair=str(r.get("score","")).split(" vs ")
        for p in pair:
            m=re.match(r"\s*(\d+)",p)
            if m: vals.append(int(m.group(1)))
    return vals
scores=innings_scores(venue)
first=[]; second=[]
for r in venue:
    pair=str(r.get("score","")).split(" vs ")
    nums=[]
    for part in pair:
        m=re.match(r"\s*(\d+)",part)
        if m: nums.append(int(m.group(1)))
    if len(nums)==2: first.append(nums[0]); second.append(nums[1])
avg1=round(sum(first)/len(first),1) if first else "—"
avg2=round(sum(second)/len(second),1) if second else "—"
high_chase=[]; low_defence=[]
for r in venue:
    result=str(r.get("result","")).casefold()
    pair=str(r.get("score","")).split(" vs ")
    nums=[]
    for part in pair:
        m=re.match(r"\s*(\d+)",part)
        if m: nums.append(int(m.group(1)))
    if len(nums)==2 and "won by" in result:
        if "wicket" in result:
            high_chase.append(max(nums))
        elif "run" in result:
            low_defence.append(min(nums))
txt(48,615,f"AVG 1ST: {avg1}   AVG 2ND: {avg2}",11,True,NAVY)
txt(48,635,f"HIGHEST: {max(scores) if scores else '—'}   LOWEST: {min(scores) if scores else '—'}",11,True,NAVY)
txt(48,654,f"H. CHASE: {max(high_chase) if high_chase else '—'}   L. DEFENCE: {min(low_defence) if low_defence else '—'}",10,True,NAVY)
# 4. Same ground
panel(LX,690,LW,148,"LAST 5 MATCHES ON SAME GROUND")
subhead(x1,736,cw,f'{A["name"]} vs OTHER',NAVY); subhead(x2,736,cw,f'{B["name"]} vs OTHER',BLUE)
by=(DATA.get("same_ground_last_5") or {}).get("by_team",{})
for team,x in ((A,x1),(B,x2)):
    rows=(by.get(team["name"]) or [])[:5]
    for i in range(5):
        yy=762+i*14
        if i%2==0:d.rectangle((x,yy,x+cw,yy+14),fill=PALE)
        rec=rows[i] if i<len(rows) else {}
        fit(x+5,yy+1,short_score(rec.get("score")),cw-42,10)
        badge(x+cw-24,yy-2,outcome(rec,team["name"]))

# Right column player grids: 11 exact XI names, 11 numbered recent-match columns, BAT/BALL subrows.
RX,RW=575,541
def player_grid(y,h,team,color):
    panel(RX,y,RW,h,f'{team["name"].upper()} (PLAYERS) (11) - ACCORDING (BEST TO NEXT)',color)
    x=RX+12; top=y+43; namew=92; typew=34; cell=(RW-24-namew-typew)/11
    headerh=25
    d.rectangle((x,top,RX+RW-12,top+headerh),fill=NAVY)
    txt(x+5,top+5,"PLAYER",11,True,WHITE)
    txt(x+namew+typew/2,top+5,"TYPE",10,True,WHITE,"ma")
    for j in range(11): txt(x+namew+typew+(j+.5)*cell,top+5,str(j+1),10,True,WHITE,"ma")
    rowh=(h-43-headerh-10)/22
    for i,p in enumerate(team["players"]):
        hist=(p.get("recent_matches") or [])[:11]
        yy=top+headerh+i*2*rowh
        fill="#edf3f8" if i%2==0 else WHITE
        d.rectangle((x,yy,x+namew,yy+2*rowh),fill=fill,outline=EDGE,width=1)
        fit(x+4,yy+max(0,rowh*.55-6),p["name"],namew-7,10,True)
        for k,(label,key) in enumerate((("BAT","batting"),("BALL","bowling"))):
            ry=yy+k*rowh
            d.rectangle((x+namew,ry,x+namew+typew,ry+rowh),fill="#e4edf5",outline=EDGE,width=1)
            txt(x+namew+typew/2,ry+max(0,rowh/2-6),label,9,True,INK,"ma")
            for j in range(11):
                xx=x+namew+typew+j*cell
                d.rectangle((xx,ry,xx+cell,ry+rowh),fill=fill,outline=EDGE,width=1)
                if j<len(hist):
                    stat=hist[j].get(key) or {}
                    value=stat.get("runs") if key=="batting" else stat.get("wickets")
                    txt(xx+cell/2,ry+max(0,rowh/2-6),value if value is not None else "—",9,False,INK,"ma")
player_grid(126,350,A,NAVY)
player_grid(494,344,B,TEAL)

# Fixture-specific subtitle footer is deliberately minimal, as in the reference.
footer=f'{M.get("date","")} • {M.get("time","")} • {M.get("venue","")}'
txt(36,846,footer,9,False,MUTED)
out=ROOT/"output"/"cricket_match_analysis.png"
out.parent.mkdir(parents=True,exist_ok=True)
im.save(out)
print(f"Rendered approved-format image: {out} ({W}x{H})")
