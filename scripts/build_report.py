#!/usr/bin/env python3
"""Build one consolidated, side-by-side cricket research Excel sheet."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from fixture_time import parse_fixture_kickoff
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.worksheet.page import PageMargins
from research_record_utils import is_completed_match_before_target, is_completed_team_form_before_target
try:
    from venue_names import canonical_ground
except ModuleNotFoundError:
    from scripts.venue_names import canonical_ground
from validate_research_ready import derive_ground_stats
try:
    from report_player_selection import select_report_players
except ModuleNotFoundError:
    from scripts.report_player_selection import select_report_players

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "research.json"
DEST = ROOT / "output" / "cricket_research_report.xlsx"
NAVY, PALE, WHITE, GREY = "17365D", "EAF1F8", "FFFFFF", "666666"
EDGE = Side(style="thin", color="B7C9D6")
ROLE_ORDER = ("Batsman", "All rounder", "Bowler", "Unverified")

def clean(x):
    return "" if x is None else x


def role_group(role, verified=False):
    if verified is False:
        return "Unverified"
    r = " ".join(re.sub(r"[^a-z]+", " ", str(role or "").casefold()).split())
    if any(k in r for k in ("all round", "allround")):
        return "All rounder"
    if any(k in r for k in ("bowl", "spinner", "pace", "fast bowler")):
        return "Bowler"
    if any(k in r for k in ("bat", "batter", "batsman", "opening")):
        return "Batsman"
    return "Unverified"

def normalize_player_name(name):
    """Normalize names for exact dismissal matching without fuzzy substitutions."""
    return " ".join(str(name or "").casefold().split())

def is_dismissed(player, dismissed_names):
    player_name = normalize_player_name(player.get("name"))
    return bool(player_name) and player_name in dismissed_names


def players_for_report(team_players, xi_is_verified, dismissed_names=None):
    """Keep squad/history rows intact; dismissals are only live-strip state."""
    return select_report_players(
        team_players,
        partial_squad_report=not bool(xi_is_verified),
        live_dismissed_players=dismissed_names or set(),
    )


def verified_xi_names(xi, team_name, match_key):
    """Return XI names only when fixture binding and exact 11-name uniqueness hold."""
    if str(xi.get("status", "")).casefold() != "confirmed" or xi.get("target_match_key") != match_key:
        return None
    names = xi.get("teams", {}).get(str(team_name or ""), [])
    normalized = [normalize_player_name(name) for name in names]
    if len(names) != 11 or any(not name for name in normalized) or len(set(normalized)) != 11:
        return None
    return set(normalized)

def unique_recent_matches(records):
    """Collapse provider duplicates without merging distinct T20 formats."""
    unique = {}
    for match in records or []:
        date = str(match.get("date") or "")
        opponent = normalize_player_name(match.get("opponent"))
        match_format = str(match.get("format") or "").upper()
        if not date or not opponent:
            continue
        key = (date, opponent, match_format)
        prior = unique.setdefault(key, match)
        if prior is match:
            continue
        for field in ("batting", "bowling"):
            target = prior.setdefault(field, {})
            for stat, value in (match.get(field) or {}).items():
                if value not in (None, "") and target.get(stat) in (None, ""):
                    target[stat] = value
    return sorted(unique.values(), key=lambda item: str(item.get("date") or ""), reverse=True)


def merge_player_history_rows(shared_records, retained_records):
    """Merge independently collected player rows before rendering."""
    return unique_recent_matches(list(shared_records or []) + list(retained_records or []))


def match_value(match, kind):
    data = match.get(kind) or {}
    date = clean(match.get("date"))
    opponent = clean(match.get("opponent"))
    venue = clean(match.get("venue"))
    context = " | ".join(str(x) for x in (date, f"vs {opponent}" if opponent else "", venue) if x)
    if kind == "batting":
        fields = [
            f"Runs: {clean(data.get('runs'))}" if data.get("runs") is not None else "",
            f"Balls: {clean(data.get('balls'))}" if data.get("balls") is not None else "",
            f"4s: {clean(data.get('fours'))}" if data.get("fours") is not None else "",
            f"6s: {clean(data.get('sixes'))}" if data.get("sixes") is not None else "",
            f"Dismissal: {clean(data.get('dismissal'))}" if data.get("dismissal") else "",
        ]
    else:
        fields = [
            f"Overs: {clean(data.get('overs'))}" if data.get("overs") is not None else "",
            f"Maidens: {clean(data.get('maidens'))}" if data.get("maidens") is not None else "",
            f"Runs: {clean(data.get('runs'))}" if data.get("runs") is not None else "",
            f"Wickets: {clean(data.get('wickets'))}" if data.get("wickets") is not None else "",
            f"Econ: {clean(data.get('economy'))}" if data.get("economy") is not None else "",
        ]
    detail = " | ".join(x for x in fields if x)
    return "\n".join(x for x in (context, detail) if x)

def style_range(ws, min_row, max_row, min_col, max_col, header_rows=()):
    for row in ws.iter_rows(min_row=min_row, max_row=max(max_row, min_row), min_col=min_col, max_col=max_col):
        for c in row:
            c.border = Border(left=EDGE, right=EDGE, top=EDGE, bottom=EDGE)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if c.row in header_rows:
                c.font = Font(name="Arial", size=7, bold=True, color=WHITE)
                c.fill = PatternFill("solid", fgColor=NAVY)
            else:
                c.font = Font(name="Arial", size=7, color="222222")
                if c.row % 2 == 0:
                    c.fill = PatternFill("solid", fgColor=PALE)

def main():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    # Each collector writes validated records directly into this shared research
    # document. Each report panel reads its own section evidence directly.
    def shared_rows(section=None, record_type="match", player=None):
        rows = []
        if record_type == "player_appearance":
            for team in data.get("teams") or []:
                for person in team.get("players") or []:
                    person_name = str(person.get("name") or "")
                    if player and normalize_player_name(person_name) != normalize_player_name(player):
                        continue
                    for match_row in person.get("recent_matches") or []:
                        if not isinstance(match_row, dict):
                            continue
                        enriched = dict(match_row)
                        enriched.setdefault("player", person_name)
                        enriched.setdefault("team", team.get("name"))
                        rows.append(enriched)
        elif record_type == "team_form":
            for team_name, team_rows in (data.get("team_last_5") or {}).items():
                for item in team_rows or []:
                    if isinstance(item, dict):
                        enriched = dict(item)
                        enriched.setdefault("team", team_name)
                        rows.append(enriched)
        elif record_type == "match":
            rows.extend(item for item in (data.get("h2h_last_5") or []) if isinstance(item, dict))
            rows.extend(item for item in (data.get("venue_last_10_matches") or []) if isinstance(item, dict))
            same = data.get("same_ground_last_5") or {}
            rows.extend(item for item in (same.get("matches") or []) if isinstance(item, dict))
            for team_rows in (same.get("by_team") or {}).values():
                rows.extend(item for item in team_rows or [] if isinstance(item, dict))
            for item in data.get("official_league_records") or []:
                if isinstance(item, dict) and str(item.get("record_type") or "match") == "match":
                    rows.append(item)
            for team_name, team_rows in (data.get("team_last_5") or {}).items():
                for item in team_rows or []:
                    if not isinstance(item, dict):
                        continue
                    enriched = dict(item)
                    opponent = str(enriched.get("opponent") or "").strip()
                    own_score = str(enriched.get("score") or "").strip()
                    opp_score = str(enriched.get("opponent_score") or "").strip()
                    if opponent and own_score and opp_score:
                        enriched.setdefault("teams", team_name + " vs " + opponent)
                        enriched["score"] = own_score + " vs " + opp_score
                    if enriched.get("teams") and enriched.get("score"):
                        rows.append(enriched)
        return rows

    match = data.get("target_match", {})
    teams = data.get("teams", [])[:2]
    live_state = data.get("live_state", {})
    # Only apply dismissals from a fresh scorecard snapshot for the exact live fixture.
    # A past match's stale dismissal list must never strip names from the official XI report.
    match_started = False
    snapshot_is_fresh = False
    try:
        local_now = datetime.now(ZoneInfo("Asia/Kolkata"))
        start = parse_fixture_kickoff(match)
        match_started = local_now >= start
        updated_text = str(live_state.get("last_updated") or "")
        updated_at = datetime.fromisoformat(updated_text.replace("Z","+00:00"))
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
        match_id = str(match.get("cricbuzz_match_id") or "")
        source_text = str(live_state.get("source") or "")
        fixture_binding = (str(live_state.get("cricbuzz_match_id") or "") == match_id) or (bool(match_id) and match_id in source_text)
        snapshot_is_fresh = (local_now-updated_at.astimezone(ZoneInfo("Asia/Kolkata"))) <= timedelta(minutes=15) and bool(match_id) and fixture_binding
    except (ValueError, IndexError):
        match_started = False
        snapshot_is_fresh = False
    apply_dismissals = match_started and snapshot_is_fresh
    dismissed_names = {
        normalize_player_name(name)
        for name in (live_state.get("dismissed_players", []) if apply_dismissals else [])
        if normalize_player_name(name)
    }

    # Keep the complete published squads until both exact-fixture official XIs
    # are verified. The moment both XIs pass validation, remove every non-XI
    # name; do not wait for a fixed pre-kickoff cutoff or infer a lineup.
    xi = data.get("official_playing_xi") or {}
    match_key = "|".join(str(match.get(k) or "") for k in ("team_1", "team_2", "date"))
    xi_names = {str(t.get("name") or ""): verified_xi_names(xi, str(t.get("name") or ""), match_key)
                for t in teams[:2]}
    xi_is_verified = len(teams[:2]) == 2 and all(names is not None for names in xi_names.values())
    if xi_is_verified:
        xi_is_verified = all(
            len({normalize_player_name(p.get("name")) for p in team.get("players", [])
                 if normalize_player_name(p.get("name"))} & xi_names.get(str(team.get("name") or ""), set())) == 11
            for team in teams[:2]
        )
    if xi_is_verified:
        for team in teams[:2]:
            team_name = str(team.get("name") or "")
            team["players"] = [p for p in team.get("players", [])
                               if normalize_player_name(p.get("name")) in xi_names.get(team_name, set())]
    else:
        print("Published squad list retained; filter to the verified XI automatically when available.")

    team_names = [clean(t.get("name")) or f"Team {i+1}" for i, t in enumerate(teams)]
    while len(teams) < 2:
        teams.append({"name": f"Team {len(teams)+1}", "players": []})
        team_names.append(teams[-1]["name"])

    wb = Workbook()
    ws = wb.active
    ws.title = "Complete Comparison"
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.page_margins = PageMargins(left=.18, right=.18, top=.25, bottom=.25, header=.1, footer=.1)
    ws.oddFooter.right.text = "Page &P of &N"

    # Two equal team blocks: player name + record type + ten match columns.
    total_cols = 24
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    ws.cell(1, 1, f'{team_names[0].upper()}  vs  {team_names[1].upper()}')
    ws.cell(1, 1).font = Font(name="Arial", size=16, bold=True, color=WHITE)
    ws.cell(1, 1).fill = PatternFill("solid", fgColor=NAVY)
    ws.cell(1, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells("A2:X2")
    ws["A2"] = f'{clean(match.get("competition"))} | {clean(match.get("date"))} | {clean(match.get("time"))} | {clean(match.get("venue"))}'
    ws["A2"].font = Font(name="Arial", size=8, italic=True, color=GREY)
    ws["A2"].alignment = Alignment(horizontal="center")

    ws.merge_cells("A4:L4")
    ws["A4"] = team_names[0]
    ws.merge_cells("M4:X4")
    ws["M4"] = team_names[1]
    for cell in (ws["A4"], ws["M4"]):
        cell.font = Font(name="Arial", size=10, bold=True, color=WHITE)
        cell.fill = PatternFill("solid", fgColor="355F86")
        cell.alignment = Alignment(horizontal="center")

    headers = ["Player", "Record"] + [f"Recent {i}" for i in range(1, 11)]
    for j, h in enumerate(headers, 1):
        ws.cell(5, j, h)
        ws.cell(5, j+12, h)
    style_range(ws, 5, 5, 1, 24, header_rows=(5,))

    row = 6
    for group in ROLE_ORDER:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=24)
        c = ws.cell(row, 1, group.upper())
        c.font = Font(name="Arial", size=9, bold=True, color=WHITE)
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(horizontal="left")
        row += 1

        grouped = []
        for team in teams:
            # Dismissals belong to the live-match strip, never to the player
            # history list. Keep every published-squad member until both exact-
            # fixture XIs are verified; after that, the XI filter above leaves
            # the eleven official players for this section.
            report_players = players_for_report(
                team.get("players", []), xi_is_verified, dismissed_names
            )
            players = [
                p for p in report_players
                if p.get("name")
                and role_group(p.get("role"), p.get("role_verified", False)) == group
            ]
            grouped.append(players)

        max_players = max((len(p) for p in grouped), default=0)
        if max_players == 0:
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=24)
            ws.cell(row, 1, f"No role-verified {group.lower()} records available; player histories are listed under UNVERIFIED.")
            ws.cell(row, 1).font = Font(name="Arial", size=7, italic=True, color=GREY)
            row += 1
            continue

        for idx in range(max_players):
            for team_idx in range(2):
                base = 1 if team_idx == 0 else 13
                plist = grouped[team_idx]
                if idx >= len(plist):
                    continue
                p = plist[idx]
                # Merge the section records with this player row’s retained history.
                matches = merge_player_history_rows(
                    shared_rows(record_type="player_appearance", player=p.get("name")),
                    p.get("recent_matches"),
                )[:10]
                for subrow, kind, label in ((row, "batting", "Batting"), (row+1, "bowling", "Bowling")):
                    ws.cell(subrow, base, clean(p.get("name")))
                    ws.cell(subrow, base+1, label)
                    for k in range(10):
                        value = match_value(matches[k], kind) if k < len(matches) else ""
                        if not matches:
                            if str(p.get("history_status") or "") == "no_prior_appearances_confirmed":
                                value = "No prior T20 appearances (verified by two independent sources)"
                            elif str(p.get("history_status") or "") == "no_verified_records_in_checked_sources":
                                value = "No verified records retrieved; prior appearances are not ruled out"
                            else:
                                value = "No verified appearance in retained history"
                        ws.cell(subrow, base+2+k, value)
            row += 2
        style_range(ws, row - max_players*2, row-1, 1, 24)

    # Ground history is included in the same worksheet/workbook.
    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=8)
    c = ws.cell(row, 1, f'GROUND — LAST 10 COMPLETED MATCHES | {clean(match.get("venue"))}')
    c.font = Font(name="Arial", size=9, bold=True, color=WHITE)
    c.fill = PatternFill("solid", fgColor=NAVY)
    row += 1
    ground_headers = ["No.", "Date", "Teams", "Score", "Competition", "Result", "Format", "Source", "Venue"]
    for j, h in enumerate(ground_headers, 1):
        ws.cell(row, j, h)
    style_range(ws, row, row, 1, 8, header_rows=(row,))
    header_row = row
    all_match_rows = [item for item in shared_rows() if is_completed_match_before_target(item, match.get('date'))]
    target_venue = canonical_ground(match.get("venue"))
    # Combine independently collected scorecards with the venue section evidence.
    # Incomplete records must never suppress the verified fallback sample.
    venue_candidates = all_match_rows + [
        item for item in (data.get("venue_last_10_matches") or [])
        if is_completed_match_before_target(item, match.get('date'))
    ]
    venue_by_key = {}
    for item in venue_candidates:
        row_venue = canonical_ground(item.get("venue"))
        if not target_venue or target_venue not in row_venue:
            continue
        score_parts = re.split(r"\s+vs\s+", str(item.get("score") or ""), maxsplit=1, flags=re.I)
        score_totals = []
        for part in score_parts:
            score_match = re.match(r"\s*(\d+)", part)
            if score_match:
                score_totals.append(int(score_match.group(1)))
        if len(score_totals) != 2 or not item.get("date"):
            continue
        key = (str(item.get("date")), tuple(sorted(score_totals)))
        venue_by_key.setdefault(key, item)
    venue_rows = sorted(venue_by_key.values(), key=lambda item: str(item.get("date") or ""), reverse=True)
    for i, item in enumerate(venue_rows[:10], 1):
        row += 1
        vals = [i, item.get("date"), item.get("teams"), item.get("score"), item.get("competition"), item.get("result"), item.get("format"), item.get("source"), item.get("venue")]
        for j, v in enumerate(vals, 1):
            ws.cell(row, j, clean(v))
    if row > header_row:
        style_range(ws, header_row+1, row, 1, 9)

    # Derive venue metrics from the same cross-provider pool used to build the
    # last-ten panel; fall back to retained verified metrics only when the pool
    # cannot yet produce a profile.
    ground_stats = derive_ground_stats(venue_rows)[0] or data.get("ground_stats") or {}
    if ground_stats:
        row += 1
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        c = ws.cell(row, 1, f"GROUND PROFILE — {clean(match.get('venue'))}")
        c.font = Font(name="Arial", size=9, bold=True, color=WHITE)
        c.fill = PatternFill("solid", fgColor=NAVY)
        row += 1
        if ground_stats.get("sample_size") is not None:
            stats_rows = [
                ("Sample size", ground_stats.get("sample_size")),
                ("Average 1st innings", ground_stats.get("average_first_innings")),
                ("Average 2nd innings", ground_stats.get("average_second_innings")),
                ("Highest innings", ground_stats.get("highest_innings")),
                ("Lowest completed innings", ground_stats.get("lowest_completed_innings")),
                ("Highest successful chase", ground_stats.get("highest_successful_chase")),
                ("Lowest successful defence", ground_stats.get("lowest_successful_defence")),
                ("Sample note", ground_stats.get("note")),
            ]
        else:
            stats_rows = [
                ("ILT20 all-time matches", ground_stats.get("ilt20_all_time", {}).get("matches")),
                ("ILT20 all-time average 1st innings", ground_stats.get("ilt20_all_time", {}).get("average_first_innings")),
                ("ILT20 all-time average 2nd innings", ground_stats.get("ilt20_all_time", {}).get("average_second_innings")),
                ("ILT20 2026 matches", ground_stats.get("ilt20_2026", {}).get("matches")),
                ("ILT20 2026 average 1st innings", ground_stats.get("ilt20_2026", {}).get("average_first_innings")),
                ("ILT20 2026 average 2nd innings", ground_stats.get("ilt20_2026", {}).get("average_second_innings")),
                ("ILT20 2026 chasing wins", ground_stats.get("ilt20_2026", {}).get("chasing_wins")),
                ("ILT20 2026 chase win rate", ground_stats.get("chasing_win_rate_ilt20_2026")),
                ("Wicket share — pace", ground_stats.get("pace_wicket_share")),
                ("Wicket share — spin", ground_stats.get("spin_wicket_share")),
                ("Average powerplay runs", ground_stats.get("t20_phase_average_runs", {}).get("powerplay")),
                ("Average middle-overs runs", ground_stats.get("t20_phase_average_runs", {}).get("middle")),
                ("Average death-overs runs", ground_stats.get("t20_phase_average_runs", {}).get("death")),
            ]
        for label, value in stats_rows:
            ws.cell(row, 1, label)
            ws.cell(row, 2, clean(value))
            row += 1
        style_range(ws, row - len(stats_rows), row - 1, 1, 2)
        row += 1

    # Keep the dedicated five-match same-ground panel separate from the last-ten
    # venue sample; these are different sections in the required report layout.
    # Build each team's own five most recent target-venue matches from the
    # shared pool, regardless of which collector/provider originally supplied them.
    # The venue panel above remains the separate last-ten sample across all teams.
    target_venue_norm = canonical_ground(match.get("venue"))
    # Team-form rows are adapted locally from their section-owned evidence.
    # query the canonical match pool once to avoid duplicate team-oriented copies.
    shared_match_pool = shared_rows(record_type="match")
    for team_name in team_names[:2]:
        candidates = []
        for item in shared_match_pool:
            sides = [normalize_player_name(x) for x in re.split(r"\s+vs\.?\s+", str(item.get("teams") or ""), flags=re.I)]
            venue_norm = canonical_ground(item.get("venue"))
            if normalize_player_name(team_name) in sides and target_venue_norm and target_venue_norm in venue_norm and is_completed_match_before_target(item, match.get("date")):
                opponent = next((x for x in sides if x != normalize_player_name(team_name)), "")
                enriched = dict(item)
                enriched.setdefault("opponent", opponent)
                candidates.append(enriched)
        same_rows = sorted(candidates, key=lambda item: str(item.get("date") or ""), reverse=True)
        # Deduplicate the same scorecard collected by different providers.
        deduped_same = {}
        for item in same_rows:
            key = (str(item.get("date") or ""), normalize_player_name(item.get("opponent")), str(item.get("score") or ""))
            deduped_same.setdefault(key, item)
        same_rows = list(deduped_same.values())[:5]
        add_same_title = f"{team_name.upper()} — LAST 5 MATCHES AT {clean(match.get('venue'))}"
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=8)
        c = ws.cell(row, 1, add_same_title)
        c.font = Font(name="Arial", size=9, bold=True, color=WHITE)
        c.fill = PatternFill("solid", fgColor=NAVY)
        row += 1
        same_headers = ["No.", "Date", "Team", "Opponent", "Score", "Result", "Format", "Source"]
        for j, h in enumerate(same_headers, 1): ws.cell(row, j, h)
        style_range(ws, row, row, 1, len(same_headers), header_rows=(row,))
        same_header_row = row
        for i, item in enumerate(same_rows[:5], 1):
            row += 1
            vals = [i, item.get("date"), team_name, item.get("opponent"), item.get("score"),
                    item.get("result"), item.get("format"), item.get("source")]
            for j, value in enumerate(vals, 1): ws.cell(row, j, clean(value))
        if row > same_header_row: style_range(ws, same_header_row + 1, row, 1, len(same_headers))
        row += 1

    # Recent team form and head-to-head results, with source URLs.
    def add_result_table(title, headers, records, keys):
        nonlocal row
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(headers))
        c = ws.cell(row, 1, title)
        c.font = Font(name="Arial", size=9, bold=True, color=WHITE)
        c.fill = PatternFill("solid", fgColor=NAVY)
        row += 1
        for j, h in enumerate(headers, 1):
            ws.cell(row, j, h)
        style_range(ws, row, row, 1, len(headers), header_rows=(row,))
        hr = row
        for record in records:
            row += 1
            for j, key in enumerate(keys, 1):
                ws.cell(row, j, clean(record.get(key)))
        if row > hr:
            style_range(ws, hr + 1, row, 1, len(headers))
        row += 1

    for team_name in team_names:
        add_result_table(
            f"{team_name.upper()} — LAST 5 COMPLETED MATCHES",
            ["Date", "Opponent", "Team score", "Opponent score", "Result", "Source"],
            sorted(
                [item for item in (shared_rows(record_type="team_form") or data.get("team_last_5", {}).get(team_name, []))
                 if (not item.get("team") or item.get("team") == team_name)
                 and is_completed_team_form_before_target(item, match.get("date"))],
                key=lambda item: str(item.get("date") or ""), reverse=True
            ),
            ["date", "opponent", "score", "opponent_score", "result", "source"],
        )
    add_result_table(
        "HEAD-TO-HEAD — LAST 5 MEETINGS",
        ["Date", "Teams", "Score", "Result", "Venue", "Source"],
        sorted(
            [item for item in all_match_rows
             if sorted(" ".join(side.casefold().split()) for side in re.split(r"\s+vs\s+", str(item.get("teams") or ""), flags=re.I))
             == sorted(" ".join(str(name).casefold().split()) for name in team_names[:2])],
            key=lambda item: str(item.get("date") or ""), reverse=True
        )[:5] or [item for item in (data.get("h2h_last_5") or [])
                  if is_completed_match_before_target(item, match.get('date'))][:5],
        ["date", "teams", "score", "result", "venue", "source"],
    )

    # Compact, one-page A3 landscape print layout.
    for col in range(1, 25):
        letter = get_column_letter(col)
        ws.column_dimensions[letter].width = 15 if col in (1, 13) else (8 if col in (2, 14) else 9)
    ws.row_dimensions[2].height = 18
    ws.freeze_panes = "C6"
    ws.print_area = f"A1:X{row}"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.sheet_view.zoomScale = 45

    # Live dismissal filtering affects the active ranked list only; source/history data is preserved.
    ws.merge_cells("A3:X3")
    if apply_dismissals and dismissed_names:
        listed = ", ".join(sorted(dismissed_names))
        status = f"LIVE DISMISSAL STATUS — {listed}. Dismissed players remain in the player-history list; historical rows are retained."
    elif apply_dismissals:
        status = "LIVE DISMISSAL STATUS — no dismissals in the fresh exact-fixture snapshot. Player-history rows are retained."
    else:
        status = "LIVE DISMISSAL STATUS — fresh exact-fixture dismissal data unavailable or stale; no dismissal state applied. Player-history rows are retained."
    ws["A3"] = status
    ws["A3"].font = Font(name="Arial", size=8, bold=True, color="9C0006" if dismissed_names else GREY)
    ws["A3"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    populated = any(p.get("name") for t in teams for p in t.get("players", []))
    if not populated:
        ws["A3"] = status + " | TEMPLATE — player names, last-10 records and venue history are not populated yet."
    DEST.parent.mkdir(parents=True, exist_ok=True)
    wb.save(DEST)
    print(f"Created {DEST}")

if __name__ == "__main__":
    main()
