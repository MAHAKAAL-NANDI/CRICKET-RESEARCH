#!/usr/bin/env python3
"""Render the cricket research data as a compact two-column, squared PDF report."""
import json
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "research.json"
OUT = ROOT / "output" / "cricket_match_analysis_pre_match_stats.pdf"
NAVY = colors.HexColor("#17365D")
BLUE = colors.HexColor("#355F86")
PALE = colors.HexColor("#EAF1F8")
INK = colors.HexColor("#17212B")
MUTED = colors.HexColor("#5D6873")


def txt(c, x, y, value, size=6.2, color=INK, bold=False):
    c.setFillColor(color)
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    c.drawString(x, y, str(value or "—")[:155])


def section(c, x, y, w, title):
    c.setFillColor(NAVY)
    c.roundRect(x, y-14, w, 16, 3, fill=1, stroke=0)
    txt(c, x+5, y-9, title.upper(), 7.2, colors.white, True)
    return y-21


def rows(c, x, y, w, headers, records, fields, limit=None, size=5.5):
    records = records[:limit] if limit else records
    c.setFillColor(PALE)
    c.rect(x, y-12, w, 13, fill=1, stroke=0)
    colw = w / len(headers)
    for i, h in enumerate(headers):
        txt(c, x+i*colw+2, y-8, h, size, NAVY, True)
    y -= 15
    for idx, rec in enumerate(records):
        if idx % 2 == 0:
            c.setFillColor(colors.HexColor("#F7F9FB"))
            c.rect(x, y-10, w, 11, fill=1, stroke=0)
        for i, key in enumerate(fields):
            txt(c, x+i*colw+2, y-7, rec.get(key, "—"), size)
        y -= 11
    return y-4


def player_stats(player):
    recent = (player.get("recent_matches") or [])[:10]
    bat = [str((m.get("batting") or {}).get("score") or (m.get("batting") or {}).get("runs") or "—") for m in recent]
    bowl = [str((m.get("bowling") or {}).get("figures") or ((m.get("bowling") or {}).get("wickets") or "—")) for m in recent]
    return {"name": player.get("name", ""), "role": player.get("role", ""), "bat": ", ".join(bat[:5]), "bowl": ", ".join(bowl[:5]), "matches": len(recent)}


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    teams = data.get("teams") or []
    if len(teams) != 2:
        raise SystemExit("Report blocked: exactly two teams are required.")
    if any(len([p for p in t.get("players", []) if p.get("name")]) != 11 for t in teams):
        raise SystemExit("Report blocked: each team must have exactly 11 named players.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    W, H = landscape(A3)
    c = canvas.Canvas(str(OUT), pagesize=(W, H))
    margin, gap = 18, 10
    colw = (W - 2*margin - gap)/2
    left, right = margin, margin+colw+gap
    c.setFillColor(NAVY)
    c.roundRect(margin, H-48, W-2*margin, 30, 5, fill=1, stroke=0)
    txt(c, margin+10, H-29, "CRICKET MATCH ANALYSIS & PRE-MATCH STATS", 14, colors.white, True)
    txt(c, margin+10, H-42, f'{match.get("team_1","")} vs {match.get("team_2","")} | {match.get("date","")} | {match.get("time","")} | {match.get("venue","")}', 7.3, colors.white)
    y0 = H-62

    y = section(c, left, y0, colw, "Last 5 head to head")
    y = rows(c, left, y, colw, ["Date","Teams","Score","Result"], data.get("h2h_last_5",[]), ["date","teams","score","result"], 5, 5.3)
    y = section(c, left, y, colw, "Last 5 matches — overall form")
    for team in teams:
        name = team.get("name","")
        txt(c,left+2,y,name,6.5,BLUE,True); y-=10
        y = rows(c,left,y,colw,["Date","Opponent","Scores","W/L"],data.get("team_last_5",{}).get(name,[]),["date","opponent","score","result"],5,5.2)
    y = section(c,left,y,colw,"Last 10 matches at today's venue")
    y = rows(c,left,y,colw,["Date","Teams","Score","Result"],data.get("venue_last_10_matches",[]),["date","teams","score","result"],10,5.1)
    stats = data.get("ground_stats") or {}
    profile = stats.get("ilt20_2026") or {}
    txt(c,left+2,y,f"Venue profile ({profile.get('matches','—')} matches): avg 1st {profile.get('average_first_innings','—')} | avg 2nd {profile.get('average_second_innings','—')} | chasing wins {profile.get('chasing_wins','—')} | chase rate {stats.get('chasing_win_rate_ilt20_2026','—')}",5.5)
    y-=13
    txt(c,left+2,y,f"Pace wicket share {stats.get('pace_wicket_share','—')} | Spin wicket share {stats.get('spin_wicket_share','—')} | Phase averages PP/Middle/Death: {((stats.get('t20_phase_average_runs') or {}).get('powerplay','—'))}/{((stats.get('t20_phase_average_runs') or {}).get('middle','—'))}/{((stats.get('t20_phase_average_runs') or {}).get('death','—'))}",5.3)

    y = section(c,right,y0,colw,"Last 5 same-ground matches")
    venue = match.get("venue","").split(",")[0].casefold()
    same = [r for r in data.get("venue_last_10_matches",[]) if venue in str(r.get("venue","")).casefold()]
    y = rows(c,right,y,colw,["Date","Teams","Score","Result"],same,["date","teams","score","result"],5,5.1)
    for team in teams:
        y = section(c,right,y,colw,f"Team XI — {team.get('name','')} | batting & bowling recent records")
        players = [player_stats(p) for p in team.get("players",[]) if p.get("name")]
        y = rows(c,right,y,colw,["Player (role)","Batting recent scores","Bowling figures"],[{"name":f'{p["name"]} ({p["role"]})',"bat":p["bat"],"bowl":p["bowl"]} for p in players],["name","bat","bowl"],11,4.6)
    c.setStrokeColor(colors.HexColor("#B7C9D6"))
    c.rect(margin, 12, W-2*margin, H-24, fill=0, stroke=1)
    c.setFillColor(MUTED)
    c.setFont("Helvetica",5.5)
    c.drawRightString(W-margin,18,"Sources are retained in research.json | Unavailable data is shown as —; no estimates inserted")
    c.save()
    print(f"Created {OUT}")


if __name__ == "__main__":
    main()
