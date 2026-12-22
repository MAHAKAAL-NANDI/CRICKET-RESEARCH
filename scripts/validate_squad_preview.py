#!/usr/bin/env python3
"""Validate a clearly labelled squad preview and every shared research panel."""
import json
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parents[1] / "data" / "research.json"


def valid_https(url):
    parsed = urlparse(str(url or ""))
    return parsed.scheme == "https" and bool(parsed.netloc)


def require_records(records, count, label, fields):
    if not isinstance(records, list) or len(records) < count:
        raise SystemExit(f"Squad preview blocked: {label} has {len(records) if isinstance(records, list) else 0}/{count} records.")
    for row in records[:count]:
        if not isinstance(row, dict) or not all(row.get(field) for field in fields):
            raise SystemExit(f"Squad preview blocked: {label} contains an incomplete or unsourced record.")
        source = row.get("source_url") or row.get("source")
        if not valid_https(source):
            raise SystemExit(f"Squad preview blocked: {label} contains a record without HTTPS provenance.")


def venue_key(row):
    import re
    parts = re.split(r"\s+vs\s+", str(row.get("score") or ""), maxsplit=1, flags=re.I)
    if len(parts) != 2:
        return None
    totals = []
    for part in parts:
        match = re.match(r"\s*(\d+)", part)
        if not match:
            return None
        totals.append(int(match.group(1)))
    if not row.get("date"):
        return None
    return str(row["date"]), tuple(sorted(totals))


def validate_sections(data, expected):
    h2h = data.get("h2h_last_5") or []
    require_records(h2h, 5, "head-to-head last five", ("date", "teams", "score", "result", "source"))
    h2h_keys = [(str(r["date"]), str(r["teams"]).casefold(), str(r["score"])) for r in h2h[:5]]
    if len(set(h2h_keys)) != 5:
        raise SystemExit("Squad preview blocked: head-to-head sample must contain five unique matches.")

    venue = data.get("venue_last_10_matches") or []
    require_records(venue, 10, "exact-ground last ten", ("date", "teams", "score", "result", "venue", "source"))
    keys = [venue_key(row) for row in venue[:10]]
    if any(key is None for key in keys) or len(set(keys)) != 10:
        raise SystemExit("Squad preview blocked: exact-ground last ten must contain ten unique, parseable scorecards.")

    forms = data.get("team_last_5") or {}
    same = data.get("same_ground_last_5") or {}
    if same.get("verified") is not True:
        raise SystemExit("Squad preview blocked: same-ground last-five sample is not verified.")
    same_matches = same.get("matches") or []
    require_records(same_matches, 5, "same-ground last five matches overall", ("date", "teams", "score", "result", "venue", "source"))
    same_keys = [venue_key(row) for row in same_matches[:5]]
    if any(key is None for key in same_keys) or len(set(same_keys)) != 5:
        raise SystemExit("Squad preview blocked: same-ground last-five sample must contain five unique, parseable scorecards.")

    # The report's same-ground panel is the five most recent fixtures at this
    # ground overall, regardless of which teams played them. It is not a
    # requirement that either target team individually has five appearances.
    for team in expected:
        require_records(forms.get(team) or [], 5, f"{team} overall form", ("date", "opponent", "score", "opponent_score", "result", "source"))


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    match = data.get("target_match") or {}
    expected = [str(match.get("team_1") or ""), str(match.get("team_2") or "")]
    key = "|".join(expected + [str(match.get("date") or "")])
    try:
        time_text = str(match.get("time") or "").strip().split()[0]
        kickoff = datetime.strptime(str(match.get("date") or "") + " " + time_text, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    except (ValueError, IndexError):
        raise SystemExit("Squad preview blocked: fixture date/time cannot be verified.")
    if datetime.now(ZoneInfo("Asia/Kolkata")) >= kickoff:
        receipts = (data.get("image_preview_delivery") or {}, data.get("image_delivery") or {})
        existing_page = any(
            receipt.get("target_match_key") == key and bool(receipt.get("sent_at"))
            and isinstance(receipt.get("telegram_message_id"), int)
            and not isinstance(receipt.get("telegram_message_id"), bool)
            and receipt.get("telegram_message_id") > 0 for receipt in receipts
        )
        if os.getenv("ALLOW_LIVE_REFRESH", "").casefold() != "true" or not existing_page:
            raise SystemExit("Squad preview blocked: kickoff has passed; only an explicitly requested refresh of this fixture's existing Telegram page is allowed.")

    squad = data.get("squad_source") or {}
    status = str(squad.get("status") or "")
    source = str(squad.get("source") or "")
    match_squad = status == "published_match_squads"
    roster_preview = (
        status == "published_squad"
        and squad.get("fixture_key") == key
        and "roster" in str(squad.get("note") or "").casefold()
        and "not" in str(squad.get("note") or "").casefold()
        and len(match.get("ilt20_roster_urls") or []) == 2
        and all(valid_https(u) and urlparse(u).netloc.casefold().endswith("ilt20.ae")
                for u in (match.get("ilt20_roster_urls") or []))
    )
    if squad.get("fixture_key") != key or not valid_https(source) or not (match_squad or roster_preview):
        raise SystemExit("Squad preview blocked: no fixture-bound published squad or verified official roster sources.")

    teams = data.get("teams") or []
    if len(teams) != 2 or [str(t.get("name") or "") for t in teams] != expected or not all(expected):
        raise SystemExit("Squad preview blocked: team records do not match the target fixture.")
    stat_rows = 0
    for team in teams:
        players = [str(p.get("name") or "").strip() for p in team.get("players", [])]
        players = [p for p in players if p]
        if not 11 <= len(players) <= 30 or len({p.casefold() for p in players}) != len(players):
            raise SystemExit(f"Squad preview blocked: {team.get('name')} must have 11–30 distinct roster names; found {len(players)}.")
        for player in team.get("players") or []:
            for field in ("batting", "bowling"):
                value = player.get(field)
                if isinstance(value, dict) and value:
                    stat_rows += 1
            for record in player.get("recent_matches") or []:
                if (isinstance(record.get("batting"), dict) and record.get("batting")) or (isinstance(record.get("bowling"), dict) and record.get("bowling")):
                    stat_rows += 1
    if stat_rows == 0:
        raise SystemExit("Squad preview blocked: player histories/statistics are empty.")
    validate_sections(data, expected)
    print("Squad preview ready: fixture-bound squads, player statistics, H2H, overall form, exact-ground last ten and same-ground last five are verified. NOT the official playing XI.")


if __name__ == "__main__":
    main()
