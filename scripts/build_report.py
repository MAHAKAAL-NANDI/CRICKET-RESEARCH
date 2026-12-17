#!/usr/bin/env python3
"""Create an A4-printable cricket research workbook from verified JSON data."""
import json
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.worksheet.page import PageMargins

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "research.json"
DEST = ROOT / "output" / "cricket_research_report.xlsx"
NAVY, PALE, WHITE, GREY = "17365D", "EAF1F8", "FFFFFF", "666666"
EDGE = Side(style="thin", color="B7C9D6")

def val(x):
    return "" if x is None else x

def prepare(ws, landscape=True):
    ws.sheet_view.showGridLines = False
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=.25, right=.25, top=.45, bottom=.45, header=.2, footer=.2)
    ws.oddFooter.right.text = "Page &P of &N"

def heading(ws, text, columns):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=columns)
    c = ws.cell(1, 1, text)
    c.font = Font(name="Arial", size=15, bold=True, color=WHITE)
    c.fill = PatternFill("solid", fgColor=NAVY)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

def table_style(ws, header, last, columns):
    for row in ws.iter_rows(min_row=header, max_row=max(header, last), max_col=columns):
        for c in row:
            c.border = Border(left=EDGE, right=EDGE, top=EDGE, bottom=EDGE)
            c.alignment = Alignment(vertical="center", wrap_text=True)
            if c.row == header:
                c.font = Font(name="Arial", size=8, bold=True, color=WHITE)
                c.fill = PatternFill("solid", fgColor=NAVY)
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            else:
                c.font = Font(name="Arial", size=8, color="222222")
                if c.row % 2 == 0:
                    c.fill = PatternFill("solid", fgColor=PALE)

def main():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    match = data.get("target_match", {})
    DEST.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Match Overview"
    prepare(ws, False)
    heading(ws, "CRICKET MATCH RESEARCH", 4)
    details = [
        ("Target match", f'{val(match.get("team_1"))} v {val(match.get("team_2"))}'),
        ("Date", val(match.get("date"))),
        ("Competition", val(match.get("competition"))),
        ("Format", val(match.get("format"))),
        ("Venue", val(match.get("venue"))),
        ("Player research", "Latest 10 completed matches before target match; batting and bowling shown separately."),
        ("Ground research", "Latest 10 completed matches at this venue before target match."),
        ("Data policy", "Blank = unavailable/not entered. No estimated or invented statistics.")
    ]
    for r, (label, value) in enumerate(details, 3):
        ws.cell(r, 1, label).font = Font(bold=True, color=NAVY)
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
        ws.cell(r, 2, value)
    ws.column_dimensions["A"].width = 22
    for col in "BCD": ws.column_dimensions[col].width = 25

    ground = wb.create_sheet("Ground Last 10")
    prepare(ground)
    heading(ground, f'GROUND LAST 10 — {val(match.get("venue"))}', 7)
    gh = ["No.", "Date", "Teams", "Competition", "Result", "Format", "Source"]
    for j, h in enumerate(gh, 1): ground.cell(3, j, h)
    records = data.get("venue_last_10_matches", [])[:10]
    for i, item in enumerate(records, 1):
        vals = [i, item.get("date"), item.get("teams"), item.get("competition"), item.get("result"), item.get("format"), item.get("source")]
        for j, x in enumerate(vals, 1): ground.cell(i+3, j, val(x))
    table_style(ground, 3, 3+len(records), 7)
    for col, width in zip("ABCDEFG", [6, 13, 28, 22, 24, 12, 30]): ground.column_dimensions[col].width = width
    ground.freeze_panes = "A4"

    used_names = set()
    for n, team in enumerate(data.get("teams", [])[:2], 1):
        base = (team.get("name") or f"Team {n}")[:31]
        name, suffix = base, 2
        while name in used_names or name in wb.sheetnames:
            name = f"{base[:27]}_{suffix}"; suffix += 1
        used_names.add(name)
        sh = wb.create_sheet(name)
        prepare(sh)
        heading(sh, f'TEAM {n}: {val(team.get("name"))} — PLAYER LAST 10', 13)
        headers = ["Player", "Role", "Record"] + [f"Match {k}" for k in range(1, 11)]
        for j, h in enumerate(headers, 1): sh.cell(3, j, h)
        row = 4
        for player in team.get("players", [])[:11]:
            matches = player.get("recent_matches", [])[:10]
            bat, bowl = [], []
            for m in matches:
                b, bw = m.get("batting") or {}, m.get("bowling") or {}
                bat.append(f'{val(b.get("runs"))} ({val(b.get("balls"))})')
                bowl.append(f'{val(bw.get("wickets"))}/{val(bw.get("runs"))} ({val(bw.get("overs"))} ov)')
            for label, values in (("Batting", bat), ("Bowling", bowl)):
                sh.cell(row, 1, val(player.get("name")))
                sh.cell(row, 2, val(player.get("role")))
                sh.cell(row, 3, label)
                for k in range(10): sh.cell(row, 4+k, values[k] if k < len(values) else "")
                row += 1
        table_style(sh, 3, row-1, 13)
        sh.column_dimensions["A"].width = 21
        sh.column_dimensions["B"].width = 12
        sh.column_dimensions["C"].width = 11
        for col in range(4, 14): sh.column_dimensions[chr(64+col)].width = 12
        sh.freeze_panes = "D4"
        sh.auto_filter.ref = f"A3:M{max(3,row-1)}"
        sh.print_title_rows = "1:3"

    # Clear warning in an unpopulated starter template.
    populated = any(p.get("name") for t in data.get("teams", []) for p in t.get("players", []))
    if not populated:
        ws["A13"] = "STATUS"
        ws["A13"].font = Font(bold=True, color="9C0006")
        ws.merge_cells("B13:D13")
        ws["B13"] = "TEMPLATE ONLY — enter match details, XIs and verified records in data/research.json."
        ws["B13"].font = Font(bold=True, color="9C0006")
    wb.save(DEST)
    print(f"Created {DEST}")

if __name__ == "__main__":
    main()
