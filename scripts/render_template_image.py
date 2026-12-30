#!/usr/bin/env python3
"""Render the user-approved square two-column cricket stats alert template."""
import json, re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont
try:
    from venue_names import canonical_ground
except ModuleNotFoundError:
    from scripts.venue_names import canonical_ground
from report_spec import REPORT_WIDTH, REPORT_HEIGHT
from fixture_time import parse_fixture_kickoff
from research_record_utils import is_completed_match_before_target, is_completed_team_form_before_target
from cricket_metrics import overs_to_legal_balls
ROOT=Path(__file__).resolve().parents[1]
DATA=json.loads((ROOT/"data/research.json").read_text(encoding="utf-8"))
def shared_rows(record_type="match", sections=None, player=None):
    """Read report evidence directly from the shared research document."""
    if record_type == "player_profile" and player:
        for team in DATA.get("teams") or []:
            for person in team.get("players") or []:
                if norm(person.get("name")) == norm(player):
                    profile = person.get("opencricket_profile") or {}
                    if not isinstance(profile, dict) or not profile:
                        return []
                    return [{
                        "opencricket_career": profile.get("career") or profile.get("opencricket_career") or {},
                        "opencricket_matches": profile.get("matches") or profile.get("opencricket_matches") or [],
                        "opencricket_source": profile.get("source_url") or profile.get("source") or "",
                    }]
    if record_type == "player_appearance" and player:
        for team in DATA.get("teams") or []:
            for person in team.get("players") or []:
                if norm(person.get("name")) == norm(player):
                    return list(person.get("recent_matches") or [])
    if record_type == "team_form":
        return [
            dict(row, team=row.get("team") or team_name)
            for team_name, rows in (DATA.get("team_last_5") or {}).items()
            for row in (rows or []) if isinstance(row, dict)
        ]
    # Match panels use their own directly stored section arrays below. Do not
    # cross-pool unrelated panels here, which can introduce duplicates.
    if record_type == "match":
        return []
    return []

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
    expected_key="|".join([str(MATCH.get("team_1") or ""),str(MATCH.get("team_2") or ""),str(MATCH.get("date") or "")])
    if XI.get("target_match_key") != expected_key:
        raise SystemExit("Render blocked: confirmed XI is not bound to this exact fixture.")
    for team in TEAMS:
        xi_names=xi_teams.get(team.get("name"),[])
        by_name={player_key(p.get("name")):p for p in team.get("players",[]) if p.get("name")}
        if len(xi_names)!=11 or len({player_key(n) for n in xi_names})!=11:
            raise SystemExit(f"Render blocked: {team.get('name')} does not have exactly 11 distinct official XI names.")
        if any(player_key(n) not in by_name for n in xi_names):
            raise SystemExit(f"Render blocked: researched player records do not cover the complete official XI for {team.get('name')}.")
        team["players"]=[by_name[player_key(n)] for n in xi_names]
# Apply confirmed dismissals only when the snapshot is tied to this exact fixture and match ID.
live_state=DATA.get("live_state") or {}
try:
    local_now=datetime.now(ZoneInfo("Asia/Kolkata"))
    kickoff=parse_fixture_kickoff(MATCH)
    match_id=str(MATCH.get("cricbuzz_match_id") or "")
    snapshot_match_id=str(live_state.get("match_id") or "")
    dismissal_snapshot_fresh=(local_now>=kickoff and bool(match_id) and snapshot_match_id==match_id)
except (ValueError,IndexError):
    dismissal_snapshot_fresh=False
if dismissal_snapshot_fresh:
    dismissed={player_key(n) for n in live_state.get("dismissed_players",[]) if player_key(n)}
    for team in TEAMS:
        listed=team.get("players",[])
        team["players"]=[p for p in listed if player_key(p.get("name")) not in dismissed]
        print(f"Live dismissal status: removed {len(listed)-len(team['players'])} dismissed player(s) for {team.get('name')}.")
A,B=TEAMS
W,H=REPORT_WIDTH,REPORT_HEIGHT
# Keep the square two-column report, but give the player tables substantially more room.
# All existing layout coordinates scale proportionally to the larger canonical canvas.
SCALE=2
LAYOUT=W/1152
# Approved Claude alert palette: black striped backdrop, gold accents, cream text,
# Scorchers orange and Thunder teal. Stripe colors are pre-composited with the
# specified 80% black overlay for the final raster output.
im=Image.new("RGB",(W*SCALE,H*SCALE),"#0A0A0A"); d=ImageDraw.Draw(im)
stripe_colors=["#1C0808","#221406","#1F1C06","#06130C","#060C18","#0F0814"]
stripe_width=max(1,round(80*SCALE*LAYOUT))
for sx in range(0,W*SCALE,stripe_width):
    d.rectangle((sx,0,min(W*SCALE-1,sx+stripe_width-1),H*SCALE-1),fill=stripe_colors[(sx//stripe_width)%len(stripe_colors)])
F="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"; FB="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
NAVY="#0A0A0A"; TEAM_A="#FF5A00"; TEAL="#0095A8"; GREEN="#2BD67B"; RED="#B83A2E"; WHITE="#0E0E0E"; TEXTWHITE="#F5F0E1"; INK="#F5F0E1"; EDGE="#B8860B"; PALE="#080808"; LIGHT="#181818"; CHIP_TEXT="#FFFFFF"
_FONT_PATH_CACHE = {}

def font(n,b=False):
    # Prefer the reference design's Space Grotesk / Inter fonts when installed.
    # Search installed font folders once, so CI and the delivery runner use them
    # even when distro package paths differ. DejaVu remains the fallback.
    key = "bold" if b else "regular"
    path = _FONT_PATH_CACHE.get(key)
    if path is None:
        preferred = (
            ("/usr/share/fonts/truetype/space-grotesk/SpaceGrotesk-Bold.ttf",
             "/usr/share/fonts/truetype/inter/Inter-Bold.ttf") if b else
            ("/usr/share/fonts/truetype/inter/Inter-Regular.ttf",)
        )
        for candidate in preferred:
            try:
                ImageFont.truetype(candidate, 12)
                path = candidate
                break
            except OSError:
                continue
        if path is None:
            font_root = Path("/usr/share/fonts")
            patterns = ("*SpaceGrotesk-Bold*.ttf", "*Inter-Bold*.ttf") if b else ("*Inter-Regular*.ttf",)
            for pattern in patterns:
                matches = sorted(font_root.rglob(pattern)) if font_root.exists() else []
                if matches:
                    path = str(matches[0])
                    break
        _FONT_PATH_CACHE[key] = path
    if path:
        try:
            return ImageFont.truetype(path,round(n*SCALE*LAYOUT))
        except OSError:
            pass
    try:return ImageFont.truetype(FB if b else F,round(n*SCALE*LAYOUT))
    except:return ImageFont.load_default()
def txt(x,y,s,n=10,b=False,c=INK,anchor="mm"):
    d.text((x*SCALE*LAYOUT,y*SCALE*LAYOUT),str(s or ""),font=font(n,b),fill=c,anchor=anchor)
def fit(x,y,s,w,n=10,b=False,c=INK,anchor="mm",mn=6):
    s=str(s or "")
    while n>mn and d.textbbox((0,0),s,font=font(n,b))[2]>w*SCALE*LAYOUT:n-=1
    txt(x,y,s,n,b,c,anchor)
def panel(x,y,w,h):
    global d
    box=(round(x*SCALE*LAYOUT),round(y*SCALE*LAYOUT),round((x+w)*SCALE*LAYOUT),round((y+h)*SCALE*LAYOUT))
    region=im.crop(box).convert("RGBA")
    tint=Image.new("RGBA",region.size,(8,8,8,235))
    im.paste(Image.alpha_composite(region,tint).convert("RGB"),box[:2])
    d=ImageDraw.Draw(im)
    d.rounded_rectangle(box,radius=16*SCALE*LAYOUT,outline=EDGE,width=max(1,round(SCALE*LAYOUT)))
def bar(x,y,w,h,s,c=NAVY,n=13):
    fit(x+w/2,y+h/2,s,w-10,n,True,"#FFD23F")
    d.rectangle((x*SCALE*LAYOUT,(y+h)*SCALE*LAYOUT,(x+w)*SCALE*LAYOUT,(y+h+1.5)*SCALE*LAYOUT),fill=EDGE)
def cell(x,y,w,h,s="",bg=WHITE,n=8,b=False,c=INK,align="center",mn=5):
    d.rectangle((x*SCALE*LAYOUT,y*SCALE*LAYOUT,(x+w)*SCALE*LAYOUT,(y+h)*SCALE*LAYOUT),fill=bg,outline=EDGE,width=max(1,round(SCALE*LAYOUT)))
    anchor="mm" if align=="center" else "lm"; xx=x+w/2 if align=="center" else x+3
    fit(xx,y+h/2,s,w-5,n,b,c,anchor,mn)
def pill(x,y,w,h,s):
    col="#1B7F4B" if s=="W" else "#B83A2E" if s=="L" else "#4B5563"
    d.rounded_rectangle((x*SCALE*LAYOUT,y*SCALE*LAYOUT,(x+w)*SCALE*LAYOUT,(y+h)*SCALE*LAYOUT),radius=5*SCALE*LAYOUT,fill=col); fit(x+w/2,y+h/2,s,w-4,9,True,"#FFFFFF")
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
    shared=shared_rows("player_appearance",player=player.get("name"))
    source_rows=shared or (player.get("recent_matches") or [])
    for r in source_rows:
        k=(str(r.get("date") or ""),norm(r.get("opponent")))
        if all(k) and k not in seen:seen[k]=r
    return sorted(seen.values(),key=lambda r:str(r.get("date") or ""),reverse=True)[:10]
# Header strip — only the requested fixture identifiers; no report title/caption.
d.rectangle((20*SCALE*LAYOUT,10*SCALE*LAYOUT,1132*SCALE*LAYOUT,92*SCALE*LAYOUT),fill="#000000")
panel(20,10,1112,82)
d.rectangle((20*SCALE*LAYOUT,89*SCALE*LAYOUT,1132*SCALE*LAYOUT,92*SCALE*LAYOUT),fill="#FFD23F")
partial_squad_report = str(XI.get("status","")).casefold() != "confirmed"
title_left=str(MATCH.get("team_1","")); title_mid=" vs "; title_right=str(MATCH.get("team_2",""))
title_size=30; title_font=font(title_size,True)
while title_size>18 and sum(d.textbbox((0,0),part,font=title_font)[2] for part in (title_left,title_mid,title_right))>1060*SCALE*LAYOUT:
    title_size-=1; title_font=font(title_size,True)
total_title_width=sum(d.textbbox((0,0),part,font=title_font)[2] for part in (title_left,title_mid,title_right))
title_x=(576*SCALE*LAYOUT)-(total_title_width/2)
for part,color in ((title_left,"#F5F0E1"),(title_mid,"#FFD23F"),(title_right,"#F5F0E1")):
    d.text((title_x,35*SCALE*LAYOUT),part,font=title_font,fill=color,anchor="lm")
    title_x+=d.textbbox((0,0),part,font=title_font)[2]
fit(576,70,f'{MATCH.get("venue","")} • {MATCH.get("time","")}',1060,18,True,INK)

# Live names are shown only from a fresh, fixture-bound scorecard snapshot.
live_display = live_state.get("live_display") or {}
live_display_fresh = False
try:
    checked_at = datetime.fromisoformat(str(live_display.get("checked_at") or "").replace("Z", "+00:00"))
    if checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    live_display_fresh = (dismissal_snapshot_fresh and live_display.get("status") == "live" and
                          datetime.now(ZoneInfo("Asia/Kolkata")) - checked_at.astimezone(ZoneInfo("Asia/Kolkata")) <= __import__("datetime").timedelta(minutes=15))
except (TypeError, ValueError):
    live_display_fresh = False

def draw_live_match_strip():
    if not live_display_fresh:
        return
    x, y, w, h = 20, 100, 1112, 64
    panel(x, y, w, h)
    half = (w - 10) // 2
    left, right = x + 4, x + 5 + half
    cell(left, y + 3, half, 17, str(live_display.get("batting_team") or "BATTING") + " • BATTING", TEAM_A, 10, True, CHIP_TEXT)
    cell(right, y + 3, half, 17, str(live_display.get("bowling_team") or "BOWLING") + " • BOWLING", TEAL, 10, True, CHIP_TEXT)
    batters = " • ".join(str(n) for n in (live_display.get("current_batters") or [])[:2] if n) or "Not confirmed"
    if live_display.get("next_expected_batter"):
        batters += " | NEXT EXPECTED: " + str(live_display["next_expected_batter"])
    bowler = "CURRENT: " + str(live_display.get("current_bowler") or "Not confirmed")
    bowler += " | NEXT EXPECTED: " + str(live_display.get("next_expected_bowler") or "Not confirmed")
    cell(left, y + 21, half, 36, batters, PALE, 11, True, INK, "left", 7)
    cell(right, y + 21, half, 36, bowler, PALE, 11, True, INK, "left", 7)

draw_live_match_strip()
# Main column cards on left
LX, LW=34,520
RX2=598
SY=180
def h2h():
    x,y,w,h=LX,SY,LW,150; panel(x,y,w,h); bar(x+3,y+3,w-6,27,"LAST 5 HEAD TO HEAD","#B8860B",13)
    half=(w-10)//2; x1=x+4; x2=x+5+half
    cell(x1,y+31,half,20,A["name"],TEAM_A,10,True,CHIP_TEXT); cell(x2,y+31,half,20,B["name"],TEAL,10,True,CHIP_TEXT)
    all_rows=[r for r in shared_rows() if is_completed_match_before_target(r, MATCH.get('date'))]
    target_pair=sorted((norm(A["name"]),norm(B["name"])))
    rows=sorted(
        [r for r in all_rows
         if sorted(norm(side) for side in str(r.get("teams") or "").split(" vs "))==target_pair],
        key=lambda r:str(r.get("date") or ""),reverse=True
    )[:5] or [r for r in (DATA.get("h2h_last_5") or []) if is_completed_match_before_target(r, MATCH.get("date"))][:5]
    for i in range(5):
        rec=rows[i] if i<len(rows) else {}
        for team,xx in ((A["name"],x1),(B["name"],x2)):
            own,opp,op=side(rec,team); yy=y+51+i*19
            cell(xx,yy,half-30,19,own,PALE if i%2==0 else WHITE,12,False,INK,"left",9)
            pill(xx+half-29,yy+2,24,15,win(rec.get("result"),team))
def form():
    x,y,w,h=RX2,SY,LW,150; panel(x,y,w,h); bar(x+3,y+3,w-6,27,"LAST 5 MATCHES (OVERALL FORM)","#B8860B",13)
    half=(w-10)//2; x1=x+4;x2=x+5+half
    cell(x1,y+31,half,20,A["name"],TEAM_A,9,True,CHIP_TEXT);cell(x2,y+31,half,20,B["name"],TEAL,9,True,CHIP_TEXT)
    for team,xx in ((A["name"],x1),(B["name"],x2)):
        rows=sorted(
            [r for r in shared_rows("team_form",sections=["team_last_5"])
             if norm(r.get("team"))==norm(team) and is_completed_team_form_before_target(r, MATCH.get("date"))],
            key=lambda r:str(r.get("date") or ""),reverse=True
        )[:5] or sorted(
            [r for r in ((DATA.get("team_last_5") or {}).get(team) or [])
             if is_completed_team_form_before_target(r, MATCH.get("date"))],
            key=lambda r:str(r.get("date") or ""),reverse=True
        )[:5]
        for i in range(5):
            r=rows[i] if i<len(rows) else {}; yy=y+51+i*19
            cell(xx,yy,half-30,19,f'{r.get("score","—")} vs {r.get("opponent_score","—")}',PALE if i%2==0 else WHITE,12,False,INK,"left",9)
            pill(xx+half-29,yy+2,24,15,win(r.get("result"),team))
def venue():
    # Show all ten actual fixtures (date, teams, full innings scores and result),
    # then a compact six-metric ground summary derived from those same scorecards.
    x,y,w,h=20,SY,1112,330
    panel(x,y,w,h)
    bar(x+3,y+3,w-6,27,"LAST 10 MATCHES (RECENT) ON TODAY'S MATCH VENUE","#B8860B",11)
    venue_key=canonical_ground(MATCH.get("venue"))
    rows=sorted(
        [r for r in shared_rows() if is_completed_match_before_target(r, MATCH.get('date')) and venue_key and venue_key == canonical_ground(r.get("venue"))],
        key=lambda r:str(r.get("date") or ""),reverse=True
    )[:10] or [r for r in (DATA.get("venue_last_10_matches") or []) if is_completed_match_before_target(r, MATCH.get("date")) and venue_key and venue_key in canonical_ground(r.get("venue"))][:10]
    parsed=[]
    month_names=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    for r in rows:
        teams=str(r.get("teams") or "").split(" vs ")
        score_parts=str(r.get("score") or "").split(" vs ")
        totals=[]
        for part in score_parts:
            m=re.match(r"\s*(\d+)",part)
            if m: totals.append(int(m.group(1)))
        if len(teams)!=2 or len(score_parts)!=2 or len(totals)!=2:
            continue
        result=str(r.get("result") or "")
        winner=result.split(" won by ",1)[0].strip() if " won by " in result else ""
        first_won=bool(winner and norm(winner)==norm(teams[0]))
        second_won=bool(winner and norm(winner)==norm(teams[1]))
        date=str(r.get("date") or "")
        dm=re.match(r"(\d{4})-(\d{2})-(\d{2})",date)
        date_label=(f"{dm.group(3)} {month_names[int(dm.group(2))-1]} {dm.group(1)}"
                    if dm and 1<=int(dm.group(2))<=12 else date)
        result_short=result.replace(" won by ", " W by ").replace(" lost by ", " L by ")
        parsed.append({
            "date":date_label,"teams":teams,"score":score_parts,"totals":totals,
            "result":result_short,
            "first_won":first_won,"second_won":second_won
        })
    half=(w-10)//2
    x1=x+4
    x2=x+5+half
    cell(x1,y+31,half,16,"MATCHES 1–5",TEAM_A,8,True,NAVY)
    cell(x2,y+31,half,16,"MATCHES 6–10",TEAL,8,True,WHITE)
    for col,xx in enumerate((x1,x2)):
        for i in range(5):
            idx=col*5+i
            yy=y+48+i*30
            if idx>=len(parsed):
                cell(xx,yy,half,30,"NOT VERIFIED",PALE,12,True,"#F59E0B","left",9)
                continue
            p=parsed[idx]
            bg=PALE if i%2==0 else WHITE
            line1=f'{p["date"]} • {p["teams"][0]} vs {p["teams"][1]}'
            line2=f'{p["score"][0]} vs {p["score"][1]} • {p["result"]}'
            cell(xx,yy,half,15,line1,bg,12,False,"#D4AF37","left",9)
            cell(xx,yy+15,half,15,line2,bg,12,True,INK,"left",9)
    # Exclude abandoned/partial second innings from completed-innings metrics.
    # First-innings average retains every valid first innings in the ten-match sample.
    completed=[p for p in parsed if not any(tag in p["result"].casefold()
                for tag in ("no result","abandoned","match abandoned"))]
    first_scores=[p["totals"][0] for p in parsed]
    second_scores=[p["totals"][1] for p in completed]
    avg1=round(sum(first_scores)/len(first_scores),1) if first_scores else "—"
    avg2=round(sum(second_scores)/len(second_scores),1) if second_scores else "—"
    all_scores=[score for p in completed for score in p["totals"]]
    successful_chases=[p["totals"][1] for p in completed if p["second_won"]]
    defended=[p["totals"][0] for p in completed if p["first_won"]]
    stats=[
        ("AVG 1ST",avg1),("AVG 2ND",avg2),("HIGHEST",max(all_scores) if all_scores else "—"),
        ("LOWEST",min(all_scores) if all_scores else "—"),
        ("H. CHASE",max(successful_chases) if successful_chases else "NONE"),
        ("L. DEFENCE",min(defended) if defended else "NONE")
    ]
    statw=(w-10)//3
    for i,(label,value) in enumerate(stats):
        row=i//3
        col=i%3
        xx=x+4+col*(statw+1)
        yy=y+208+row*46
        cell(xx,yy,statw,40,"",LIGHT,8)
        fit(xx+statw/2,yy+14,str(value),statw-16,22,True,"#FFD23F")
        fit(xx+statw/2,yy+31,label,statw-16,10,True,"#D4AF37")
    if len(parsed)!=10:
        fit(x+w/2,y+310,f"VERIFIED SCORECARDS: {len(parsed)}/10",w-20,9,True,"#F59E0B")
def ground():
    x,y,w,h=20,SY+158,1112,198
    panel(x,y,w,h); bar(x+3,y+3,w-6,27,"LAST 5 SAME-GROUND MATCHES — EACH TEAM","#B8860B",13)
    sample=DATA.get("same_ground_last_5") or {}
    by_team=sample.get("by_team") or {}
    teams=DATA.get("teams") or []
    if (sample.get("verified") is not True or sample.get("coverage_complete") is not True
            or len(teams) < 2):
        raise SystemExit("Report rendering blocked: same-ground history is not verified for both teams.")
    coverage = sample.get("coverage_by_team") or {}
    for team in teams[:2]:
        name = str(team.get("name") or "")
        rows = by_team.get(name) or []
        index = sample.get("coverage_index") or {}
        audited_appearances = (index.get("team_appearances_before_fixture") or {}).get(name)
        exhaustive_shortfall = (
            index.get("complete") is True
            and isinstance(audited_appearances, int) and not isinstance(audited_appearances, bool)
            and 1 <= audited_appearances < 5
            and coverage.get(name) == audited_appearances
        )
        required_count = coverage.get(name) if exhaustive_shortfall else 5
        if required_count not in (1, 2, 3, 4, 5) or len(rows) != required_count:
            raise SystemExit(
                f"Report rendering blocked: {name} same-ground panel has "
                f"{len(rows)}/{required_count or 5} verified records; exhaustive index coverage is required."
            )
    half=(w-10)//2
    for idx,team in enumerate(teams[:2]):
        xx=x+4+idx*(half+6)
        name=str(team.get("name") or f"TEAM {idx+1}")
        rows=by_team.get(name) or []
        cell(xx,y+31,half,18,name.upper()+" — LATEST 5 HERE",NAVY if idx==0 else TEAL,8,True,WHITE)
        for i,record in enumerate(rows[:5]):
            yy=y+50+i*28
            bg=PALE if i%2==0 else WHITE
            cell(xx,yy,half,14,f"{record.get('date','')} • vs {record.get('opponent','')}",bg,11,True,INK,"left",9)
            cell(xx,yy+14,half,13,f"{record.get('score','')} • {record.get('result','')}",bg,11,False,INK,"left",9)
# Player table panels at right side
RX,RW=20,1112
from report_player_selection import select_report_players

def players(team,x,y,h,headcolor):
    bar(x+3,y+3,RW-6,38,f'{team["name"].upper()} (FULL PUBLISHED SQUAD — BAT/BALL HISTORY)' if partial_squad_report else f'{team["name"].upper()} (PLAYERS LEFT) • LAST 10 MATCHES',headcolor,20)
    yy=y+42; namew=250; typew=150; colw=(RW-8-namew-typew)/10
    cell(x+4,yy,namew,28,"PUBLISHED SQUAD PLAYER" if partial_squad_report else "PLAYER","#0A0A0A",15,True,"#D4AF37")
    cell(x+4+namew,yy,typew,28,"HISTORY TYPE","#0A0A0A",13,True,"#D4AF37")
    for j in range(10):
        cell(x+4+namew+typew+j*colw,yy,colw,28,str(j+1),"#0A0A0A",15,True,"#D4AF37")
    yy+=28
    selected=select_report_players(team["players"], partial_squad_report)
    categories=("Batsman","All rounder","Bowler")
    def normalize_role(role, verified=True):
        if verified is False:
            return "Role unverified"
        r=re.sub(r"[^a-z]+"," ",str(role or "").casefold()).strip()
        if any(k in r for k in ("all round","allround")): return "All rounder"
        if any(k in r for k in ("bowl","spinner","pace","fast bowler")): return "Bowler"
        if any(k in r for k in ("bat","batter","batsman","opening")): return "Batsman"
        return "Role unverified"
    def player_strength(player, role):
        # Compare rates per actual batting/bowling appearance, not raw totals
        # that unfairly reward players with more recorded matches.
        if partial_squad_report:
            return (0, 0, 0)  # Preserve published squad order; do not inspect histories pre-XI.
        matches=hist(player)
        batting=[m.get("batting") or {} for m in matches
                 if (m.get("batting") or {}).get("runs") is not None
                 and (m.get("batting") or {}).get("status") != "did_not_bat"]
        bowling=[m.get("bowling") or {} for m in matches
                 if (m.get("bowling") or {}).get("wickets") is not None
                 and (m.get("bowling") or {}).get("status") != "did_not_bowl"]
        runs=sum(int(x.get("runs") or 0) for x in batting)
        balls=sum(int(x.get("balls") or 0) for x in batting)
        wickets=sum(int(x.get("wickets") or 0) for x in bowling)
        batting_average=runs/len(batting) if batting else 0
        strike_rate=(100*runs/balls) if balls else 0
        bowling_balls=0
        for item in bowling:
            bowling_balls += overs_to_legal_balls(item.get("overs"))
        bowling_runs=sum(int(x.get("runs") or 0) for x in bowling)
        economy=(bowling_runs/(bowling_balls/6)) if bowling_balls else 99
        wicket_rate=wickets/len(bowling) if bowling else 0
        if role=="Bowler": return (wicket_rate*20-economy, wicket_rate, -economy)
        if role=="All rounder": return (batting_average + wicket_rate*20-economy*0.5, batting_average, wicket_rate)
        return (batting_average + strike_rate*0.05, batting_average, strike_rate)
    ordered=[]
    verified_groups=[]
    for category in categories:
        group=[p for p in selected if normalize_role(p.get("role"),p.get("role_verified",True))==category]
        group.sort(key=lambda p:player_strength(p,category),reverse=True)
        if group:
            verified_groups.append((category,group))
    unknown=[p for p in selected if normalize_role(p.get("role"),p.get("role_verified",True))=="Role unverified"]
    if verified_groups:
        ordered.extend((category,p) for category,group in verified_groups for p in group)
        if unknown:
            verified_groups.append(("Role unverified",unknown))
    else:
        # Never let unverified role metadata hide otherwise verified player
        # histories. Keep the official XI order and show every available row.
        verified_groups=[("PLAYER HISTORIES • ROLE NOT VERIFIED",selected)]
    rh=26
    stripe=0
    for category,group in verified_groups:
        cell(x+4,yy,RW-8,22,category.upper()+" • BEST TO NEXT" if category in categories else category.upper(),headcolor,13,True,WHITE,"left")
        yy+=22
        for p in group:
            # Display the validated player-history records for every published squad member.
            records=hist(p)
            bg=PALE if stripe%2==0 else WHITE; stripe+=1
            profile_rows=shared_rows("player_profile",player=p.get("name"))
            profile=profile_rows[0] if profile_rows else {}
            career=profile.get("opencricket_career") or {}
            career_format=career.get("T20") or career.get("T20I") or {}
            career_bat=career_format.get("batting") or {}
            career_bowl=career_format.get("bowling") or {}
            career_label=""
            if career_bat or career_bowl:
                career_label=f" • T20 CAREER {career_bat.get(chr(114)+chr(117)+chr(110)+chr(115), 0)}R/{career_bowl.get(chr(119)+chr(105)+chr(99)+chr(107)+chr(101)+chr(116)+chr(115), 0)}W"
            cell(x+4,yy,namew,rh,p.get("name",""),bg,19,True,"#FFD23F","left")
            coverage=sum(
                1 for record in records
                if record.get("match_id")
                and any(str(source).startswith("https://") for source in
                        (record.get("sources") or ([record.get("source")] if record.get("source") else [])))
                and (bool(record.get("batting")) or bool(record.get("bowling")))
            )
            if str(p.get("history_status") or "") == "no_prior_appearances_confirmed":
                history_label="NO PRIOR T20 APPEARANCES • VERIFIED BY 2 SOURCES"
            else:
                history_label=f"{coverage}/10 SOURCED{career_label}"
            cell(x+4,yy+rh,namew,rh,history_label,bg,10,False,"#53677d","left")
            for sub,label,kind in ((0,"BAT",bats),(1,"BALL",bowls)):
                cy=yy+sub*rh;cell(x+4+namew,cy,typew,rh,label,LIGHT,13,True)
                for j in range(10):
                    if j<min(10,len(records)):
                        value=kind(records[j]) or "—"
                    elif str(p.get("history_status") or "") == "no_prior_appearances_confirmed":
                        value="NO T20"
                    else:
                        value="N/R" if j>=len(records) else "—"
                    cell(x+4+namew+typew+j*colw,cy,colw,rh,value,bg,16,True,"#6B6B6B" if value in ("DNB","N/B","N/R","—","NO T20") else INK)
            yy+=rh*2
    return yy+10
# Draw in the approved PDF sequence: venue sample + metrics, form/H2H,
# same-ground results, then the two complete player-history tables.
venue()
SY=520
h2h();form();ground()
bottom=players(A,RX,SY+368,700,TEAM_A)
bottom=players(B,RX,bottom,700,TEAL)
im=im.crop((0,0,W*SCALE,min(H*SCALE,round(bottom*SCALE*LAYOUT))))
out=ROOT/"output"/"cricket_match_analysis.png";out.parent.mkdir(parents=True,exist_ok=True)
im.save(out,optimize=True)
print(f"Rendered reference-layout PNG {out} ({im.width}x{im.height}, 2x).")
