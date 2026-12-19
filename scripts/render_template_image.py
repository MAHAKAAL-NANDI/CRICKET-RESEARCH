#!/usr/bin/env python3
"""Render the user-approved 4:3 landscape cricket stats alert template."""
import json, re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from report_spec import REPORT_WIDTH, REPORT_HEIGHT
ROOT=Path(__file__).resolve().parents[1]
DATA=json.loads((ROOT/"data/research.json").read_text(encoding="utf-8"))
MATCH=DATA["target_match"]; TEAMS=DATA["teams"][:2]
if len(TEAMS)!=2:
    raise SystemExit("Render blocked: exactly two teams are required.")
XI=DATA.get("official_playing_xi") or {}
partial_squad_report = str(XI.get("status","")).casefold() != "confirmed"
xi_teams=XI.get("teams") or {}
def player_key(value):
    return re.sub(r"[^a-z0-9]+","",str(value or "").casefold())
if partial_squad_report:
    squad=DATA.get("squad_source") or {}
    expected_key="|".join([str(MATCH.get("team_1") or ""),str(MATCH.get("team_2") or ""),str(MATCH.get("date") or "")])
    if squad.get("fixture_key") != expected_key or squad.get("status") not in {"published_match_squads","published_squad"}:
        raise SystemExit("Render blocked: published squads are not verified for this exact fixture.")
    for team in TEAMS:
        if len([p for p in team.get("players",[]) if p.get("name")]) < 11:
            raise SystemExit(f"Render blocked: published squad for {team.get('name')} is incomplete.")
else:
    for team in TEAMS:
        xi_names=xi_teams.get(team.get("name"),[])
        by_name={player_key(p.get("name")):p for p in team.get("players",[]) if p.get("name")}
        if len(xi_names)!=11 or len({player_key(n) for n in xi_names})!=11:
            raise SystemExit(f"Render blocked: {team.get('name')} does not have exactly 11 distinct official XI names.")
        if any(player_key(n) not in by_name for n in xi_names):
            raise SystemExit(f"Render blocked: researched player records do not cover the complete official XI for {team.get('name')}.")
        team["players"]=[by_name[player_key(n)] for n in xi_names]
A,B=TEAMS
W,H=REPORT_WIDTH,REPORT_HEIGHT
# Render at 2x native resolution for crisp Telegram zoom and A3 printing.
SCALE=2
im=Image.new("RGB",(W*SCALE,H*SCALE),"#eef4f9"); d=ImageDraw.Draw(im)
F="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"; FB="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
NAVY="#102e55"; TEAL="#1681a8"; GREEN="#16a085"; RED="#e65353"; WHITE="#ffffff"; INK="#172b43"; EDGE="#b8cbd9"; PALE="#f4f8fc"; LIGHT="#e6eef6"
def font(n,b=False):
    try:return ImageFont.truetype(FB if b else F,n*SCALE)
    except:return ImageFont.load_default()
def txt(x,y,s,n=10,b=False,c=INK,anchor="mm"):
    d.text((x*SCALE,y*SCALE),str(s or ""),font=font(n,b),fill=c,anchor=anchor)
def fit(x,y,s,w,n=10,b=False,c=INK,anchor="mm",mn=6):
    s=str(s or "")
    while n>mn and d.textbbox((0,0),s,font=font(n,b))[2]>w*SCALE:n-=1
    txt(x,y,s,n,b,c,anchor)
def panel(x,y,w,h):
    d.rounded_rectangle((x*SCALE,y*SCALE,(x+w)*SCALE,(y+h)*SCALE),radius=10*SCALE,fill=WHITE,outline=EDGE,width=SCALE)
def bar(x,y,w,h,s,c=NAVY,n=13):
    d.rounded_rectangle((x*SCALE,y*SCALE,(x+w)*SCALE,(y+h)*SCALE),radius=7*SCALE,fill=c)
    d.rectangle((x*SCALE,(y+h//2)*SCALE,(x+w)*SCALE,(y+h)*SCALE),fill=c); fit(x+w/2,y+h/2,s,w-10,n,True,WHITE)
def cell(x,y,w,h,s="",bg=WHITE,n=8,b=False,c=INK,align="center"):
    d.rectangle((x*SCALE,y*SCALE,(x+w)*SCALE,(y+h)*SCALE),fill=bg,outline=EDGE,width=SCALE)
    anchor="mm" if align=="center" else "lm"; xx=x+w/2 if align=="center" else x+3
    fit(xx,y+h/2,s,w-5,n,b,c,anchor,5)
def pill(x,y,w,h,s):
    col=GREEN if s=="W" else RED if s=="L" else "#778899"
    d.rounded_rectangle((x*SCALE,y*SCALE,(x+w)*SCALE,(y+h)*SCALE),radius=5*SCALE,fill=col); fit(x+w/2,y+h/2,s,w-4,8,True,WHITE)
def norm(s):return " ".join(str(s or "").casefold().split())
def win(result,team):
    r=str(result or "")
    if " won" in r:return "W" if norm(r.split(" won",1)[0]) in norm(team) else "L"
    r=norm(r)
    return "W" if r in ("win","won","w") else "L" if r in ("loss","lost","l") else "D" if "draw" in r or "tie" in r else "—"
def side(rec,team):
    t=str(rec.get("teams") or "").split(" vs "); sc=str(rec.get("score") or "").split(" vs ")
    if len(t)!=2 or len(sc)!=2:return "—","—","—"
    i=0 if norm(team)==norm(t[0]) else 1
    return sc[i],sc[1-i],t[1-i]
def bats(p):
    q=p.get("batting") or {}
    if q.get("status") == "did_not_bat": return "DNB"
    v=q.get("runs"); balls=q.get("balls")
    return "" if v is None else str(v)+(f"({balls})" if balls is not None else "")
def bowls(p):
    q=p.get("bowling") or {}; wk=q.get("wickets"); runs=q.get("runs")
    if q.get("status") == "did_not_bowl": return "N/B"
    if wk in (None,"") and runs in (None,""):return ""
    m=re.match(r"(\d+)\s*[-/]\s*(\d+)",str(wk or ""))
    return f"{m.group(1)}-{m.group(2)}" if m else (str(wk or 0) if runs is None else f"{wk or 0}-{runs}")
def hist(player):
    seen={}
    for r in player.get("recent_matches") or []:
        k=(str(r.get("date") or ""),norm(r.get("opponent")))
        if all(k) and k not in seen:seen[k]=r
    return sorted(seen.values(),key=lambda r:str(r.get("date") or ""),reverse=True)[:11]
# Header strip
panel(20,16,1112,82)
partial_squad_report = str(XI.get("status","")).casefold() != "confirmed"
txt(W/2,34,"CRICKET MATCH ANALYSIS & PRE-MATCH STATS",23,True,NAVY)
txt(W/2,79,"DNB = DID NOT BAT   •   N/B = DID NOT BOWL   •   N/R = NO VERIFIED RECORD   •   PLAYER LABEL = VERIFIED / 10",6,True,"#53677d")
fit(W/2,62,f'{MATCH.get("team_1","")} vs {MATCH.get("team_2","")} • HEAD-TO-HEAD & RECENT FORM',1060,14,False,INK)
if partial_squad_report:
    fit(W/2,84,"SQUAD PREVIEW • PUBLISHED SQUADS ONLY — NOT THE OFFICIAL PLAYING XI",1080,10,True,"#b54708")
# Main column cards on left
LX, LW=34,520
def h2h():
    x,y,w,h=LX,112,LW,150; panel(x,y,w,h); bar(x+3,y+3,w-6,27,"LAST 5 HEAD TO HEAD",NAVY,13)
    half=(w-10)//2; x1=x+4; x2=x+5+half
    cell(x1,y+31,half,20,"TEAM A",NAVY,10,True,WHITE); cell(x2,y+31,half,20,"TEAM B",TEAL,10,True,WHITE)
    rows=(DATA.get("h2h_last_5") or [])[:5]
    for i in range(5):
        rec=rows[i] if i<len(rows) else {}
        for team,xx in ((A["name"],x1),(B["name"],x2)):
            own,opp,op=side(rec,team); yy=y+51+i*19
            cell(xx,yy,half-30,19,f"{own} • {op}",PALE if i%2==0 else WHITE,8,False,INK,"left")
            pill(xx+half-29,yy+2,24,15,win(rec.get("result"),team))
def form():
    x,y,w,h=LX,270,LW,150; panel(x,y,w,h); bar(x+3,y+3,w-6,27,"LAST 5 MATCHES (OVERALL FORM)",NAVY,13)
    half=(w-10)//2; x1=x+4;x2=x+5+half
    cell(x1,y+31,half,20,A["name"],NAVY,9,True,WHITE);cell(x2,y+31,half,20,B["name"],TEAL,9,True,WHITE)
    for team,xx in ((A["name"],x1),(B["name"],x2)):
        rows=((DATA.get("team_last_5") or {}).get(team) or [])[:5]
        for i in range(5):
            r=rows[i] if i<len(rows) else {}; yy=y+51+i*19
            cell(xx,yy,half-30,19,f'{r.get("score","—")} vs {r.get("opponent_score","—")}',PALE if i%2==0 else WHITE,8,False,INK,"left")
            pill(xx+half-29,yy+2,24,15,win(r.get("result"),team))
def venue():
    x,y,w,h=LX,428,LW,190; panel(x,y,w,h); bar(x+3,y+3,w-6,27,"LAST 10 MATCHES (RECENT) ON TODAY'S MATCH VENUE",NAVY,11)
    rows=(DATA.get("venue_last_10_matches") or [])[:10]
    parsed=[]
    for r in rows:
        scores=[]
        for part in str(r.get("score") or "").split(" vs "):
            m=re.match(r"\\s*(\\d+)",part)
            if m: scores.append(int(m.group(1)))
        if len(scores)==2:
            first_team=str(r.get("teams") or "").split(" vs ")[0]
            result=str(r.get("result") or "")
            winner=result.split(" won",1)[0] if " won" in result else ""
            first_won=bool(winner and norm(winner)==norm(first_team))
            second_won=bool(winner and not first_won)
            parsed.append({"date":r.get("date",""),"first":scores[0],"second":scores[1],
                           "first_result":"W" if first_won else ("L" if second_won else "—"),
                           "second_result":"W" if second_won else ("L" if first_won else "—"),
                           "result":result})
    first_rows=parsed[:10]; second_rows=parsed[:10]
    half=(w-10)//2; x1=x+4; x2=x+5+half
    cell(x1,y+31,half,18,"BATTED 1ST",NAVY,8,True,WHITE)
    cell(x2,y+31,half,18,"BATTED 2ND",TEAL,8,True,WHITE)
    first_scores=[p["first"] for p in parsed]; second_scores=[p["second"] for p in parsed]
    avg1=round(sum(first_scores)/len(first_scores),1) if first_scores else "—"
    avg2=round(sum(second_scores)/len(second_scores),1) if second_scores else "—"
    all_scores=first_scores+second_scores
    highest=max(all_scores) if all_scores else "—"
    lowest=min(all_scores) if all_scores else "—"
    successful_chases=[p["second"] for p in parsed if p["second_result"]=="W"]
    defended=[p["first"] for p in parsed if p["first_result"]=="W"]
    stats=[("AVG 1ST",avg1),("AVG 2ND",avg2),("HIGHEST",highest),("LOWEST",lowest),
           ("H. CHASE",max(successful_chases) if successful_chases else "—"),
           ("L. DEFENCE",min(defended) if defended else "—")]
    statw=112; scorew=half-statw
    for i,(label,value) in enumerate(stats):
        yy=y+49+i*17
        cell(x1,yy,statw-34,17,label,LIGHT,6,True,INK,"left")
        cell(x1+statw-34,yy,34,17,value,PALE if i%2==0 else WHITE,6,True,INK)
    for i in range(10):
        yy=y+49+i*13
        if i<len(first_rows):
            p=first_rows[i]
            cell(x1+statw,yy,scorew-25,13,str(p["first"]),PALE if i%2==0 else WHITE,7,True,INK)
            pill(x1+half-23,yy,19,12,p["first_result"])
        if i<len(second_rows):
            p=second_rows[i]
            cell(x2,yy,half-30,13,str(p["second"]),PALE if i%2==0 else WHITE,7,True,INK,"left")
            pill(x2+half-27,yy,22,12,p["second_result"])
    if not parsed:
        fit(x+w/2,y+115,"NOT VERIFIED — SOURCE DATA UNAVAILABLE",w-20,9,True,"#b54708")
def ground():
    x,y,w,h=LX,626,LW,198; panel(x,y,w,h); bar(x+3,y+3,w-6,27,"LAST 5 MATCHES ON SAME GROUND",NAVY,13)
    half=(w-10)//2;x1=x+4;x2=x+5+half
    cell(x1,y+31,half,20,A["name"],NAVY,9,True,WHITE);cell(x2,y+31,half,20,B["name"],TEAL,9,True,WHITE)
    by=(DATA.get("same_ground_last_5") or {}).get("by_team") or {}
    if not (DATA.get("same_ground_last_5") or {}).get("verified"):
        fit(x+w/2,y+125,"NOT VERIFIED — SOURCE DATA UNAVAILABLE",w-20,10,True,"#b54708")
    for team,xx in ((A["name"],x1),(B["name"],x2)):
        rows=(by.get(team) or [])[:5]
        for i in range(5):
            r=rows[i] if i<len(rows) else {}; yy=y+51+i*28
            cell(xx,yy,half-30,28,f'{r.get("score","—")} vs {r.get("opponent_score","—")}\n{r.get("opponent","—")}',PALE if i%2==0 else WHITE,7,False,INK,"left")
            pill(xx+half-29,yy+6,24,16,win(r.get("result"),team))
# Player table panels at right side
RX,RW=574,544
def players(team,x,y,h,headcolor):
    panel(x,y,RW,h); bar(x+3,y+3,RW-6,28,f'{team["name"].upper()} (SQUAD SAMPLE — NOT CONFIRMED XI)' if partial_squad_report else f'{team["name"].upper()} (PLAYERS) (11) - ACCORDING (BEST TO NEXT)',headcolor,11)
    yy=y+31; namew=104; typew=38; colw=(RW-8-namew-typew)/11
    cell(x+4,yy,namew,20,"PLAYER",NAVY,9,True,WHITE);cell(x+4+namew,yy,typew,20,"TYPE",NAVY,8,True,WHITE)
    for j in range(11):cell(x+4+namew+typew+j*colw,yy,colw,20,str(j+1),NAVY,8,True,WHITE)
    yy+=20; rh=10 if partial_squad_report else 12
    for idx,p in enumerate(team["players"][:14 if partial_squad_report else 11]):
        records=hist(p); bg=PALE if idx%2==0 else WHITE
        cell(x+4,yy,namew,rh,p.get("name",""),bg,7,True,INK,"left")
        coverage=int(p.get("history_verified_records",len(records)))
        cell(x+4,yy+rh,namew,rh,f"{coverage}/10 VERIFIED",bg,6,False,"#53677d","left")
        for sub,label,kind in ((0,"BAT",bats),(1,"BALL",bowls)):
            cy=yy+sub*rh;cell(x+4+namew,cy,typew,rh,label,LIGHT,7,True)
            for j in range(11):
                value=(kind(records[j]) or "—") if j<min(11,len(records)) else ("N/R" if j>=len(records) else "—")
                cell(x+4+namew+typew+j*colw,cy,colw,rh,value,bg,6)
        yy+=rh*2
    # blank bottom whitespace keeps panels balanced and visual reference-like.
# draw panels
h2h();form();venue();ground()
players(A,RX,112,350,NAVY)
players(B,RX,478,346,"#159c8b")
out=ROOT/"output"/"cricket_match_analysis.png";out.parent.mkdir(parents=True,exist_ok=True)
im.save(out,optimize=True)
print(f"Rendered 4:3 landscape reference-layout PNG {out} ({W*SCALE}x{H*SCALE}, 2x).")
