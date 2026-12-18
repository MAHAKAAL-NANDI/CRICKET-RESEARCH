#!/usr/bin/env python3
"""Render the fixed 1152x864 CRICKET MATCH ANALYSIS & PRE-MATCH STATS template."""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
D=json.loads((ROOT/"data/research.json").read_text(encoding="utf-8"))
M=D.get("target_match",{})
W,H=1152,864
im=Image.new("RGB",(W,H),"#f4f7f9"); g=ImageDraw.Draw(im)
try:
    f=lambda n:ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",n)
    fb=lambda n:ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",n)
except: f=fb=lambda n:ImageFont.load_default()
navy="#17324d"; blue="#287da5"; teal="#159b91"; border="#b9c8d2"; ink="#172b3a"; pale="#f8fbfd"
def panel(x,y,w,h,title,color=navy):
    g.rounded_rectangle((x,y,x+w,y+h),radius=10,fill="white",outline=border,width=1)
    g.rounded_rectangle((x,y,x+w,y+34),radius=8,fill=color)
    g.rectangle((x,y+25,x+w,y+34),fill=color)
    g.text((x+12,y+7),title,font=fb(16),fill="white")
def txt(x,y,s,size=12,bold=False,fill=ink):
    g.text((x,y),str(s),font=fb(size) if bold else f(size),fill=fill)
def clip(s,n=42):
    s=str(s or "—")
    return s if len(s)<=n else s[:n-1]+"…"
team_names=[t.get("name","Team") for t in D.get("teams",[])[:2]]
while len(team_names)<2: team_names.append("Team "+str(len(team_names)+1))
# Header
g.rounded_rectangle((34,20,1118,108),radius=12,fill="white",outline=border,width=1)
txt(225,31,"CRICKET MATCH ANALYSIS & PRE-MATCH STATS",29,True,navy)
txt(290,70,f'{team_names[0]} vs {team_names[1]} • HEAD-TO-HEAD & RECENT FORM',17,False,ink)
g.line((38,104,1114,104),fill=teal,width=5)
# Left column exact four panels
leftx=36; leftw=522
panel(leftx,126,leftw,155,"LAST 5 HEAD TO HEAD")
txt(64,174,"TEAM A",13,True,navy); txt(320,174,"TEAM B",13,True,blue)
txt(65,202,"H2H results require source re-verification",13,False,ink)
txt(65,225,"No unverified opponent records shown",12,False,"#a34a4a")
panel(leftx,294,leftw,155,"LAST 5 MATCHES (OVERALL FORM)")
txt(64,342,team_names[0].upper(),12,True,navy); txt(320,342,team_names[1].upper(),12,True,blue)
txt(65,370,"Recent results pending correct team-source check",12)
txt(65,394,"Unverified results intentionally withheld",12,False,"#a34a4a")
panel(leftx,462,leftw,196,"LAST 10 MATCHES (RECENT) ON TODAY'S MATCH VENUE")
txt(65,510,"VENUE: "+clip(M.get("venue"),55),12,True)
txt(65,540,"Average / highest / lowest: NOT VERIFIED",12)
txt(65,565,"Chase / defend record: NOT VERIFIED",12)
txt(65,592,"Saved venue records point to a different ground.",12,False,"#a34a4a")
txt(65,616,"Sharjah statistics must be re-collected.",12,False,"#a34a4a")
panel(leftx,671,leftw,166,"LAST 5 MATCHES ON SAME GROUND")
txt(65,720,"Sharjah last-five results: NOT VERIFIED",12)
txt(65,745,"Wrong-ground records excluded from this alert.",12,False,"#a34a4a")
# Player grids right
def player_grid(x,y,w,title,color,team):
    panel(x,y,w,343,title,color)
    x0=x+12; y0=y+42; namew=116; typew=42; cellw=(w-24-namew-typew)/11
    g.rectangle((x0,y0,x+w-12,y0+25),fill=navy)
    txt(x0+4,y0+5,"PLAYER",10,True,"white"); txt(x0+namew+3,y0+5,"TYPE",10,True,"white")
    for i in range(11): txt(x0+namew+typew+i*cellw+4,y0+5,str(i+1),10,True,"white")
    players=team.get("players",[])[:11]
    for i in range(11):
        yy=y0+25+i*24
        if i%2==0:g.rectangle((x0,yy,x+w-12,yy+24),fill="#eef3f7")
        p=players[i] if i<len(players) else {}
        nm=clip(p.get("name","—"),18)
        txt(x0+4,yy+2,nm,9,True)
        txt(x0+namew+8,yy+1,"BAT",8); txt(x0+namew+8,yy+12,"BALL",8)
        hist=p.get("recent_matches",[])
        for j in range(11):
            xx=x0+namew+typew+j*cellw
            if j<len(hist):
                b=hist[j].get("batting",{}); bo=hist[j].get("bowling",{})
                bv=b.get("runs",b.get("score","—"))
                ov=bo.get("figures") or (str(bo.get("wickets","—")) if bo else "—")
            else: bv=ov="—"
            txt(xx+2,yy+1,clip(bv,5),8); txt(xx+2,yy+12,clip(ov,5),8)
            g.line((xx,yy,xx,yy+24),fill=border)
        g.rectangle((x0,yy,x+w-12,yy+24),outline=border,width=1)
    g.rectangle((x0,y0,x+w-12,y0+25+11*24),outline=border,width=1)
teams=D.get("teams",[])
teamA=teams[0] if teams else {"players":[]}; teamB=teams[1] if len(teams)>1 else {"players":[]}
player_grid(576,126,540,"TEAM A (PLAYERS) (11) - ACCORDING (BEST TO NEXT)",navy,teamA)
player_grid(576,492,540,"TEAM B (PLAYERS) (11) - ACCORDING (BEST TO NEXT)",teal,teamB)
out=ROOT/"output"/"cricket_match_analysis.png"; out.parent.mkdir(exist_ok=True); im.save(out)
print(out)
