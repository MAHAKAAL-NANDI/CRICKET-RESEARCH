#!/usr/bin/env python3
"""Render the square 1248x1248 cricket report in the saved two-column template layout."""
import json
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
D = json.loads((ROOT / "data" / "research.json").read_text(encoding="utf-8"))
M = D.get("target_match", {})
W = H = 1248
im = Image.new("RGB", (W, H), "#eaf3f9")
g = ImageDraw.Draw(im)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
COND = "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf"
def ft(n, bold=False, condensed=False):
    p = COND if condensed else (BOLD if bold else FONT)
    try: return ImageFont.truetype(p, n)
    except OSError: return ImageFont.load_default()

NAVY, TEAL = "#102f59", "#08a6a1"
BLUE, WHITE, INK = "#087da8", "#ffffff", "#10243d"
EDGE, PALE, MUTED = "#9bb9ce", "#f4f9fc", "#617487"
def rounded(box, radius=12, fill=WHITE, outline=EDGE, width=2):
    g.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
def text(x, y, value, size=16, bold=False, fill=INK, anchor=None, condensed=False):
    g.text((x,y), str(value), font=ft(size,bold,condensed), fill=fill, anchor=anchor)
def fit_text(x,y,value,maxw,size=16,bold=False,fill=INK):
    value=str(value or "—")
    while size>9 and g.textbbox((0,0),value,font=ft(size,bold))[2] > maxw: size-=1
    text(x,y,value,size,bold,fill)
def panel(x,y,w,h,title,color=NAVY):
    rounded((x,y,x+w,y+h),12,WHITE,EDGE,2)
    g.rounded_rectangle((x+2,y+2,x+w-2,y+40),radius=10,fill=color)
    g.rectangle((x+2,y+28,x+w-2,y+40),fill=color)
    text(x+w/2,y+7,title,22,True,WHITE,"ma",True)
def result_code(result):
    s=str(result or "").casefold()
    if "won" in s: return "W"
    if "lost" in s: return "L"
    if "draw" in s or "tie" in s: return "D"
    return "—"
def score_line(item):
    teams=str(item.get("teams",""))
    score=str(item.get("score",""))
    return f"{score}  |  {teams}" if score else f"{teams}  |  {item.get('result','')}"
teams=D.get("teams",[])[:2]
while len(teams)<2: teams.append({"name":f"Team {len(teams)+1}","players":[]})
A,B=teams
nameA,nameB=A.get("name","Gulf Giants"),B.get("name","Dubai Capitals")
# Top banner
rounded((18,12,1230,118),16,"#fbfdff","#c5d8e5",2)
text(624,22,"CRICKET MATCH ANALYSIS & PRE-MATCH STATS",39,True,NAVY,"ma",True)
text(624,72,f"{nameA} vs {nameB} • DP World ILT20 2026 • Qualifier 2",24,False,INK,"ma")
g.rounded_rectangle((22,108,1226,116),radius=4,fill=TEAL)

# Match identity card (upper left)
rounded((18,140,616,444),14,"#fbfdff","#c5d8e5",2)
# logo-like team marks and names
g.ellipse((48,164,236,294),fill="#fff4e7",outline="#e3a84c",width=3)
text(142,188,"GG",46,True,"#e05b22","mm",True)
text(142,242,"GULF",22,True,"#d44b1f","mm",True)
text(142,266,"GIANTS",22,True,"#d44b1f","mm",True)
g.ellipse((431,160,588,296),fill="#f2f6fc",outline="#7f9bb7",width=3)
text(510,191,"DC",45,True,NAVY,"mm",True)
text(510,245,"DUBAI",20,True,NAVY,"mm",True)
text(510,267,"CAPITALS",17,True,NAVY,"mm",True)
text(328,176,"VS",55,True,NAVY,"mm",True)
rounded((252,238,405,281),18,BLUE,BLUE,1)
text(328,246,"QUALIFIER 2",17,True,WHITE,"mm",True)
rounded((28,292,244,334),12,NAVY,NAVY,1); text(136,299,nameA,19,True,WHITE,"ma",True)
rounded((417,292,606,334),12,NAVY,NAVY,1); text(511,299,nameB,19,True,WHITE,"ma",True)
g.line((30,345,604,345),fill=EDGE,width=2)
text(318,355,"DP World ILT20 • T20",25,True,NAVY,"ma")
text(318,388,"18 December 2026 • 20:00 IST",21,False,INK,"ma")
text(318,416,"Sharjah Cricket Stadium, UAE",20,False,INK,"ma")

# Left column panels
panel(18,462,598,243,"LAST 5 HEAD TO HEAD")
# two subheaders
g.rounded_rectangle((26,506,312,543),8,fill=NAVY)
g.rounded_rectangle((320,506,608,543),8,fill=TEAL)
text(169,512,nameA,19,True,WHITE,"ma",True)
text(464,512,nameB,19,True,WHITE,"ma",True)
forms=D.get("team_last_5",{})
h2h=D.get("h2h_last_5",[])
def result_for_team(rec,team):
    result=str(rec.get("result") or "").casefold()
    if " won" in result:
        winner=result.split(" won")[0]
        return "W" if team.casefold() in winner else "L"
    return result_code(result)
for col,team_name,x0 in [(0,nameA,32),(1,nameB,326)]:
    records=h2h[:5]
    for i in range(5):
        yy=547+i*30
        if i%2==0: g.rounded_rectangle((x0,yy,x0+278,yy+27),5,fill="#f3f8fc")
        rec=records[i] if i<len(records) else {}
        line=f"{rec.get('date','—')}  {rec.get('score','') or rec.get('teams','')}"
        fit_text(x0+8,yy+5,line,220,13,False,INK)
        code=result_for_team(rec,team_name) if rec else "—"
        c={"W":"#079b56","L":"#e34242","D":"#718096"}.get(code,"#718096")
        g.rounded_rectangle((x0+245,yy+2,x0+271,yy+25),5,fill=c)
        text(x0+258,yy+4,code,14,True,WHITE,"ma")
# form panel
panel(18,722,598,154,"LAST 5 MATCHES (OVERALL FORM)")
for x0,team in [(28,nameA),(324,nameB)]:
    rounded((x0,766,x0+282,864),8,"#f7fbfe",EDGE,1)
    g.rounded_rectangle((x0,766,x0+282,798),6,fill=NAVY if team==nameA else TEAL)
    text(x0+141,771,team,18,True,WHITE,"ma",True)
    recs=(forms.get(team) or [])[:5]
    vals=" / ".join(result_code(r.get("result")) for r in recs) or "DATA PENDING"
    text(x0+141,817,vals,21,True,INK,"mm")
# venue panel
panel(18,897,598,143,"LAST 10 MATCHES (RECENT) ON TODAY'S MATCH VENUE")
rounded((28,942,606,1028),8,"#f7fbfe",EDGE,1)
venue=D.get("venue_last_10_matches",[])
first_innings=[]
for item in venue[:10]:
    scores=re.findall(r"(\\d+)(?:/\\d+)?\\s*\\(\\d+(?:\\.\\d+)?\\)",str(item.get("score") or ""))
    if scores: first_innings.append(int(scores[0]))
avg=round(sum(first_innings)/len(first_innings),1) if first_innings else None
chase=defend=0
for item in venue[:10]:
    result=str(item.get("result") or "").casefold()
    winner=result.split(" won")[0] if " won" in result else ""
    sides=str(item.get("teams") or "").split(" vs ")
    if winner and len(sides)==2:
        if winner in sides[1].casefold(): chase+=1
        elif winner in sides[0].casefold(): defend+=1
text(317,951,f"{len(venue)}/10 MATCHES • AVG 1ST INNINGS {avg if avg is not None else '—'}",16,True,NAVY,"ma")
text(317,982,f"HIGHEST {max(first_innings) if first_innings else '—'} • LOWEST {min(first_innings) if first_innings else '—'}",14,False,INK,"ma")
text(317,1006,f"CHASE WINS {chase} • DEFENCE WINS {defend}",14,False,INK,"ma")
# same ground panel
panel(18,1058,598,154,"LAST 5 MATCHES ON SAME GROUND")
for x0,team in [(28,nameA),(324,nameB)]:
    rounded((x0,1103,x0+282,1200),8,"#f7fbfe",EDGE,1)
    g.rounded_rectangle((x0,1103,x0+282,1135),6,fill=NAVY if team==nameA else TEAL)
    text(x0+141,1108,team,18,True,WHITE,"ma",True)
    same=(D.get("same_ground_last_5") or {}).get("by_team",{}).get(team,[])
    vals=" / ".join(result_code(r.get("result")) for r in same[:5]) or "NOT VERIFIED"
    text(x0+141,1152,vals,17,True,INK,"mm")

# Player history grids
def player_grid(x,y,w,h,title,color,team):
    panel(x,y,w,h,title,color)
    x0,y0=x+10,y+49
    namew,typew=124,58
    cellw=(w-20-namew-typew)/11
    headh=36
    g.rectangle((x0,y0,x+w-10,y0+headh),fill=NAVY)
    text(x0+8,y0+7,"PLAYER",15,True,WHITE)
    text(x0+namew+6,y0+7,"TYPE",15,True,WHITE)
    for j in range(11):
        text(x0+namew+typew+(j+.5)*cellw,y0+7,str(j+1),15,True,WHITE,"ma")
    rowh=(h-49-headh-12)/22
    plist=team.get("players",[])[:11]
    for i in range(11):
        p=plist[i] if i<len(plist) else {}
        hist=(p.get("recent_matches") or [])[:11]
        yy=y0+headh+i*2*rowh
        if i%2==0: g.rectangle((x0,yy,x+w-10,yy+2*rowh),fill="#edf4fa")
        # player cell spans batting + bowling rows
        g.rectangle((x0,yy,x0+namew,yy+2*rowh),fill="#f8fbfd",outline=EDGE,width=1)
        fit_text(x0+6,yy+max(2,rowh*.45-8),p.get("name",f"Player {i+1}"),namew-10,13,True,INK)
        for k,label,kind in [(0,"BAT","batting"),(1,"BALL","bowling")]:
            ry=yy+k*rowh
            g.rectangle((x0+namew,ry,x0+namew+typew,ry+rowh),fill="#e4eef6",outline=EDGE,width=1)
            text(x0+namew+typew/2,ry+max(1,rowh/2-8),label,11,True,INK,"ma")
            for j in range(11):
                xx=x0+namew+typew+j*cellw
                g.rectangle((xx,ry,xx+cellw,ry+rowh),fill="#f7fbfe" if i%2==0 else WHITE,outline=EDGE,width=1)
                if j<len(hist):
                    stat=hist[j].get(kind) or {}
                    val=stat.get("runs") if kind=="batting" else stat.get("wickets")
                    if val is None: val="—"
                    text(xx+cellw/2,ry+max(1,rowh/2-8),val,12,True if kind=="batting" else False,INK,"ma")
    # source/status footer is outside table in the panel's remaining space
    text(x+w-14,y+h-19,"BAT = runs  •  BALL = wickets",10,False,MUTED,"ra")

player_grid(632,146,598,558,"TEAM A (PLAYERS) (11) - ACCORDING (BEST TO NEXT)",NAVY,A)
player_grid(632,722,598,490,"TEAM B (PLAYERS) (11) - ACCORDING (BEST TO NEXT)",TEAL,B)

out=ROOT/"output"/"cricket_match_analysis.png"
out.parent.mkdir(exist_ok=True)
im.save(out)
print(out)
