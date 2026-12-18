#!/usr/bin/env python3
"""Render the approved square two-column cricket pre-match research template."""
import json
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[1]
DATA=json.loads((ROOT/"data/research.json").read_text(encoding="utf-8"))
MATCH=DATA["target_match"]
TEAMS=DATA["teams"][:2]
if len(TEAMS)!=2 or any(len(t.get("players",[]))!=11 for t in TEAMS):
    raise SystemExit("Cannot render: exactly two verified teams with 11 players each are required.")
A,B=TEAMS
W=H=1254
im=Image.new("RGB",(W,H),"#eef5fb")
d=ImageDraw.Draw(im)
FONT="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
NAVY="#102e55"; TEAL="#07999b"; WHITE="#ffffff"; INK="#142a45"
EDGE="#a8c2d6"; PALE="#f4f8fc"; LIGHT="#e9f2fa"; MUTED="#51677f"
ORANGE="#e46d25"; GREEN="#10a05b"; RED="#e34848"; BLUE="#1c477a"

def font(size,bold=False):
    try: return ImageFont.truetype(BOLD if bold else FONT,size)
    except OSError: return ImageFont.load_default()

def text(x,y,value,size=12,bold=False,color=INK,anchor="la"):
    d.text((x,y),str(value),font=font(size,bold),fill=color,anchor=anchor)

def fit(x,y,value,width,size=12,bold=False,color=INK,anchor="la",minimum=6):
    value=str(value or "")
    while size>minimum and d.textbbox((0,0),value,font=font(size,bold))[2]>width:
        size-=1
    text(x,y,value,size,bold,color,anchor)

def panel(x,y,w,h,fill=WHITE,outline=EDGE,radius=16):
    d.rounded_rectangle((x,y,x+w,y+h),radius=radius,fill=fill,outline=outline,width=2)

def section_bar(x,y,w,h,label,color=NAVY,size=18):
    d.rounded_rectangle((x,y,x+w,y+h),radius=9,fill=color)
    d.rectangle((x,y+h//2,x+w,y+h),fill=color)
    fit(x+w/2,y+h/2,label,w-24,size,True,WHITE,"mm",9)

def pill(x,y,w,h,label,color,size=11):
    d.rounded_rectangle((x,y,x+w,y+h),radius=6,fill=color)
    fit(x+w/2,y+h/2,label,w-8,size,True,WHITE,"mm",7)

def cell(x,y,w,h,value="",fill=WHITE,outline=EDGE,size=10,bold=False,color=INK,align="center"):
    d.rectangle((x,y,x+w,y+h),fill=fill,outline=outline,width=1)
    anchor="mm" if align=="center" else ("lm" if align=="left" else "rm")
    xx=x+w/2 if align=="center" else (x+5 if align=="left" else x+w-5)
    fit(xx,y+h/2,value,w-8,size,bold,color,anchor,6)

def normalize(value):
    return " ".join(str(value or "").casefold().split())

def unique_history(records):
    unique={}
    for record in records or []:
        date=str(record.get("date") or "")
        opponent=normalize(record.get("opponent"))
        if not date or not opponent: continue
        key=(date,opponent)
        prior=unique.setdefault(key,record)
        if prior is record: continue
        for field in ("batting","bowling"):
            target=prior.setdefault(field,{})
            for stat,value in (record.get(field) or {}).items():
                if value not in (None,"") and target.get(stat) in (None,""):
                    target[stat]=value
    return sorted(unique.values(),key=lambda r:str(r.get("date") or ""),reverse=True)[:10]

def innings_totals(score):
    totals=[]
    for part in str(score or "").split(" vs "):
        match=re.match(r"\s*(\d+)",part)
        if match: totals.append(int(match.group(1)))
    return totals if len(totals)==2 else []

def result_winner(result):
    result=str(result or "")
    if " won" in result: return result.split(" won",1)[0].strip()
    return ""

def win_code(result,team):
    winner=normalize(result_winner(result))
    if winner:
        return "W" if normalize(team) in winner else "L"
    val=normalize(result)
    if val in {"won","win","w"}: return "W"
    if val in {"lost","loss","l"}: return "L"
    if "tie" in val: return "T"
    if "no result" in val or val=="nr": return "NR"
    return "—"

def code_color(code):
    return GREEN if code=="W" else RED if code=="L" else MUTED

def side_score(record,team):
    teams=str(record.get("teams") or "").split(" vs ")
    scores=str(record.get("score") or "").split(" vs ")
    if len(teams)!=2 or len(scores)!=2: return "—","—"
    idx=0 if normalize(team)==normalize(teams[0]) else 1
    return scores[idx],scores[1-idx]

def opponent_name(record,team):
    teams=str(record.get("teams") or "").split(" vs ")
    if len(teams)!=2: return "—"
    return teams[1] if normalize(team)==normalize(teams[0]) else teams[0]

def format_bat(record):
    bat=record.get("batting") or {}
    runs=bat.get("runs")
    balls=bat.get("balls")
    if runs is None and balls is None: return ""
    if runs is None: return ""
    return str(runs)+(f"({balls})" if balls is not None else "")

def format_ball(record):
    bowl=record.get("bowling") or {}
    wickets=bowl.get("wickets")
    conceded=bowl.get("runs")
    if wickets in (None,"") and conceded in (None,""): return ""
    figures=str(wickets or 0)
    m=re.match(r"\s*(\d+)\s*[-/]\s*(\d+)",str(wickets or ""))
    if m: return f"{m.group(1)}-{m.group(2)}"
    if conceded is None: return figures
    return f"{figures}-{conceded}"

def draw_fixture_card():
    x,y,w,h=18,142,598,302
    panel(x,y,w,h,WHITE,"#d0dfeb",16)
    # Team wordmarks, VS and competition chip echo the supplied reference card.
    fit(x+28,y+45,A["name"].upper(),200,27,True,ORANGE,"lm",13)
    fit(x+w-28,y+45,B["name"].upper(),200,27,True,NAVY,"rm",13)
    text(x+w/2,y+42,"VS",48,True,NAVY,"mm")
    qualifier=str(MATCH.get("competition") or "").split("—")[-1].strip()
    d.rounded_rectangle((x+w/2-78,y+93,x+w/2+78,y+132),radius=18,fill=TEAL)
    fit(x+w/2,y+112,qualifier or "T20",140,18,True,WHITE,"mm",9)
    d.line((x+18,y+151,x+w-18,y+151),fill=EDGE,width=2)
    d.rounded_rectangle((x+12,y+153,x+240,y+194),radius=13,fill=NAVY)
    d.rounded_rectangle((x+w-240,y+153,x+w-12,y+194),radius=13,fill=NAVY)
    fit(x+126,y+174,A["name"],220,18,True,WHITE,"mm",9)
    fit(x+w-126,y+174,B["name"],220,18,True,WHITE,"mm",9)
    text(x+w/2,y+222,f'{MATCH.get("competition","")} • {MATCH.get("format","T20")}',25,True,NAVY,"mm")
    text(x+w/2,y+256,f'{MATCH.get("date","")} • {MATCH.get("time","")}',21,False,INK,"mm")
    fit(x+w/2,y+284,MATCH.get("venue",""),w-40,20,False,INK,"mm",9)

def draw_h2h():
    x,y,w,h=20,462,594,242
    panel(x,y,w,h)
    section_bar(x+3,y+3,w-6,38,"LAST 5 HEAD TO HEAD",NAVY,19)
    half=(w-10)//2
    x1=x+4; x2=x+5+half
    cell(x1,y+42,half,30,A["name"],fill=NAVY,size=15,bold=True,color=WHITE)
    cell(x2,y+42,half,30,B["name"],fill=TEAL,size=15,bold=True,color=WHITE)
    rows=(DATA.get("h2h_last_5") or [])[:5]
    row_h=32
    for i in range(5):
        rec=rows[i] if i<len(rows) else {}
        for idx,team,xx in ((0,A["name"],x1),(1,B["name"],x2)):
            own,opp=side_score(rec,team)
            opponent=opponent_name(rec,team)
            code=win_code(rec.get("result"),team)
            yy=y+72+i*row_h
            bg=PALE if i%2==0 else WHITE
            cell(xx,yy,half-42,row_h,f'{own} vs {opp} • {opponent}',fill=bg,size=10,align="left")
            pill(xx+half-39,yy+4,31,row_h-8,code,code_color(code),10)

def draw_form_panel():
    x,y,w,h=20,724,594,152
    panel(x,y,w,h)
    section_bar(x+3,y+3,w-6,34,"LAST 5 MATCHES (OVERALL FORM)",NAVY,18)
    half=(w-10)//2; x1=x+4; x2=x+5+half
    cell(x1,y+38,half,26,A["name"],fill=NAVY,size=14,bold=True,color=WHITE)
    cell(x2,y+38,half,26,B["name"],fill=TEAL,size=14,bold=True,color=WHITE)
    for team,xx in ((A["name"],x1),(B["name"],x2)):
        rows=((DATA.get("team_last_5") or {}).get(team) or [])[:5]
        for i in range(5):
            rec=rows[i] if i<len(rows) else {}
            yy=y+64+i*17
            code=win_code(rec.get("result"),team)
            own=str(rec.get("score") or "—")
            opp=str(rec.get("opponent_score") or "—")
            opponent=str(rec.get("opponent") or "—")
            cell(xx,yy,half-40,17,f'{opponent} | {own} vs {opp}',fill=PALE if i%2==0 else WHITE,size=9,align="left")
            pill(xx+half-37,yy+2,29,13,code,code_color(code),8)

def venue_metrics():
    rows=DATA.get("venue_last_10_matches") or []
    pairs=[]
    chase_scores=[]
    defended_scores=[]
    all_scores=[]
    for record in rows[:10]:
        nums=innings_totals(record.get("score"))
        if len(nums)!=2: continue
        pairs.append((nums,record))
        all_scores.extend(nums)
        result=str(record.get("result") or "").casefold()
        if re.search(r"won by\s+\d+\s+wickets?",result):
            chase_scores.append(nums[1])
        elif re.search(r"won by\s+\d+\s+runs?",result):
            defended_scores.append(nums[0])
    avg1=round(sum(pair[0][0] for pair in pairs)/len(pairs)) if pairs else "—"
    avg2=round(sum(pair[0][1] for pair in pairs)/len(pairs)) if pairs else "—"
    values=[
        ("AVG 1ST INNINGS",avg1),("AVG 2ND INNINGS",avg2),("HIGHEST INNINGS",max(all_scores) if all_scores else "—"),
        ("LOWEST INNINGS",min(all_scores) if all_scores else "—"),("HIGHEST SUCCESSFUL CHASE",max(chase_scores) if chase_scores else "—"),
        ("LOWEST SUCCESSFUL DEFENCE",min(defended_scores) if defended_scores else "—"),
    ]
    return values

def draw_venue_panel():
    x,y,w,h=20,898,594,140
    panel(x,y,w,h)
    section_bar(x+3,y+3,w-6,34,"LAST 10 MATCHES (RECENT) ON TODAY'S MATCH VENUE",NAVY,16)
    values=venue_metrics()
    tile_w=(w-8)//3
    tile_h=49
    for i,(label,value) in enumerate(values):
        col=i%3; row=i//3
        xx=x+4+col*tile_w; yy=y+38+row*tile_h
        d.rectangle((xx,yy,xx+tile_w,yy+tile_h),fill=PALE if row==0 else WHITE,outline=EDGE,width=1)
        fit(xx+tile_w/2,yy+13,label,tile_w-10,10,True,NAVY,"mm",6)
        text(xx+tile_w/2,yy+34,value,17,True,INK,"mm")

def draw_same_ground():
    x,y,w,h=20,1058,594,156
    panel(x,y,w,h)
    section_bar(x+3,y+3,w-6,34,"LAST 5 MATCHES ON SAME GROUND",NAVY,18)
    half=(w-10)//2; x1=x+4; x2=x+5+half
    cell(x1,y+38,half,25,A["name"],fill=NAVY,size=13,bold=True,color=WHITE)
    cell(x2,y+38,half,25,B["name"],fill=TEAL,size=13,bold=True,color=WHITE)
    by_team=(DATA.get("same_ground_last_5") or {}).get("by_team") or {}
    for team,xx in ((A["name"],x1),(B["name"],x2)):
        rows=(by_team.get(team) or [])[:5]
        for i in range(5):
            rec=rows[i] if i<len(rows) else {}
            yy=y+63+i*18
            code=win_code(rec.get("result"),team)
            cell(xx,yy,half-38,18,f'{rec.get("opponent","—")} | {rec.get("score","—")} vs {rec.get("opponent_score","—")}',fill=PALE if i%2==0 else WHITE,size=9,align="left")
            pill(xx+half-35,yy+2,27,14,code,code_color(code),8)

def draw_player_table(team, x,y,w,h,color,row_h):
    panel(x,y,w,h,WHITE,"#c2d5e5",16)
    section_bar(x+3,y+3,w-6,50,f'{team["name"].upper()} (PLAYERS) (11) - ACCORDING (BEST TO NEXT)',color,15)
    # Small bat/ball mark at the left edge of each team title strip.
    d.ellipse((x+18,y+16,x+34,y+32),fill=WHITE)
    d.line((x+30,y+31,x+45,y+13),fill=WHITE,width=5)
    d.line((x+33,y+32,x+48,y+14),fill=color,width=2)
    header_y=y+53
    name_w=120; type_w=48; match_w=(w-8-name_w-type_w)/11
    cell(x+4,header_y,name_w,32,"PLAYER",fill=NAVY,size=13,bold=True,color=WHITE)
    cell(x+4+name_w,header_y,type_w,32,"TYPE",fill=NAVY,size=12,bold=True,color=WHITE)
    for col in range(11):
        xx=x+4+name_w+type_w+col*match_w
        cell(xx,header_y,match_w,32,str(col+1),fill=NAVY,size=12,bold=True,color=WHITE)
    data_y=header_y+32
    for idx,player in enumerate(team["players"][:11]):
        rows=unique_history(player.get("recent_matches") or [])
        group_y=data_y+idx*row_h*2
        bg=PALE if idx%2==0 else WHITE
        cell(x+4,group_y,name_w,row_h*2,player.get("name",""),fill=bg,size=11,bold=True,align="left")
        for subrow,label,kind in ((0,"BAT","batting"),(1,"BALL","bowling")):
            yy=group_y+subrow*row_h
            cell(x+4+name_w,yy,type_w,row_h,label,fill=LIGHT,size=10,bold=True)
            for col in range(11):
                xx=x+4+name_w+type_w+col*match_w
                value=""
                if col<10 and col<len(rows):
                    value=format_bat(rows[col]) if kind=="batting" else format_ball(rows[col])
                cell(xx,yy,match_w,row_h,value,fill=bg,size=8,bold=False)
    # Show the fixture column as the upcoming match; no pre-match stats are fabricated.
    return

# Background accent and the approved two-column panel composition.
d.rounded_rectangle((8,8,W-8,H-8),radius=24,fill="#edf5fc",outline="#d2e3ef",width=2)
panel(18,12,1218,104,WHITE,"#c7d9e8",18)
text(W/2,35,"CRICKET MATCH ANALYSIS & PRE-MATCH STATS",38,True,NAVY,"mm")
fit(W/2,78,f'{MATCH.get("team_1","")} vs {MATCH.get("team_2","")} • {MATCH.get("competition","")} • {MATCH.get("format","T20")}',1160,25,False,NAVY,"mm",12)
d.rounded_rectangle((22,108,1232,116),radius=4,fill=TEAL)

draw_fixture_card()
draw_h2h()
draw_form_panel()
draw_venue_panel()
draw_same_ground()
draw_player_table(A,632,145,604,558,NAVY,20)
draw_player_table(B,632,724,604,490,TEAL,17)

out=ROOT/"output"/"cricket_match_analysis.png"
out.parent.mkdir(parents=True,exist_ok=True)
im.save(out,optimize=True)
print(f"Rendered exact reference-layout square PNG: {out} ({W}x{H})")
